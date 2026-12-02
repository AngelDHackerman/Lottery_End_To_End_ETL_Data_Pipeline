# UY-046 — the nightly pipeline's dashboard (owner, 2026-12-01: 1a, 2a, 3a).
#
# Santa Lucía has had one since PR-024; Uruguay never planned one: UY-045 needed alarms, which
# tell someone, and a dashboard tells no one. This adds what the alarms cannot show: trends that
# are not yet a failure (a step creeping toward its timeout, FetchRequests growing for no
# reason, a gold query nearing the workgroup's scan cap), and the last two weeks on one page.
#
# Its own dashboard in this stack (2a), not widgets in Santa Lucía's: that one is
# module.observability of the main stack, and nothing here changes Santa Lucía. The asset is
# measured by the EMF counts and draw_gaps, not by the object-count Lambda (3a): an open gap
# names a missing draw, an object count only says something moved.
#
# Two traps decide where the per-step numbers come from, both verified on the live account:
#   1. Step Functions' per-step metrics (ServiceIntegrationsFailed/RunTime) are dimensioned by
#      the integration TYPE, account-wide (master's PR-024). `lambda:invoke` and
#      `glue:startJobRun.sync` would mix Santa Lucía's calls with these, so per-step durations
#      are read from this machine's own execution log instead (level ALL, pipeline.tf).
#   2. The GX job runs with `--enable-metrics = false` (dq.tf), so AWS/Glue has nothing on it.
#      Its billed seconds come from the same log: ValidateSilver's TaskSucceeded output is the
#      Glue JobRun, with ExecutionTime and DPUSeconds.
# Every Logs Insights query below was run against the live log groups before it was written here.
#
# Cost: CloudWatch includes three dashboards in the free tier; with Santa Lucía's this is two.

locals {
  dashboard_name = "lottery-uy-pipeline-${var.environment}"

  # Logs Insights takes the groups as "SOURCE '<name>'" before the query.
  sfn_log_source    = "SOURCE '${aws_cloudwatch_log_group.pipeline.name}'"
  lambda_log_source = join(" | ", [for group in [aws_cloudwatch_log_group.fetch, aws_cloudwatch_log_group.silver, aws_cloudwatch_log_group.gold] : "SOURCE '${group.name}'"])
  emf_log_source    = join(" | ", [for group in [aws_cloudwatch_log_group.fetch, aws_cloudwatch_log_group.silver] : "SOURCE '${group.name}'"])

  # The execution's name, from its ARN: the console and the alarms name runs by it.
  run_from_arn = "parse execution_arn /:execution:[^:]+:(?<run>.+)$/"

  dashboard_alarms = concat(
    [aws_cloudwatch_metric_alarm.pipeline_failed.arn, aws_cloudwatch_metric_alarm.pipeline_no_success.arn],
    [for alarm in aws_cloudwatch_metric_alarm.nightly_count : alarm.arn],
  )

  ok   = "#2ca02c"
  bad  = "#d62728"
  warn = "#ff7f0e"
  info = "#1f77b4"
  alt  = "#9467bd"
  mute = "#7f7f7f"
}

resource "aws_cloudwatch_dashboard" "pipeline" {
  dashboard_name = local.dashboard_name

  dashboard_body = jsonencode({
    # One run a night: 14 days is 14 runs, the length of G4. periodOverride=auto lets each
    # widget keep its own period.
    start          = "-P14D"
    periodOverride = "auto"

    widgets = [
      {
        type = "text", x = 0, y = 0, width = 24, height = 3,
        properties = {
          markdown = trimspace(<<-EOT
            # Lotería Uruguay (DNLQ): nightly pipeline
            **Cadence:** every night at 23:30 America/Montevideo (EventBridge Scheduler). **Flow:** Fetch (Lambda) → Silver (Lambda, ECR image) → ValidateSilver (GX on Glue 5.0) → BuildGold (Lambda, 6 Athena CTAS, all or none).
            **Default window is 14 days (14 runs).** What each alarm means and what to do: `docs/runbooks/UY-045-alarmas.md`. A dry run publishes no EMF counts and skips gold.
            *Per-step durations come from the execution log, not from AWS/States: those metrics are per integration type and would mix in Santa Lucía's calls.*
          EOT
          )
        }
      },

      # --- Row 1: the five alarms ------------------------------------------------------------
      {
        type = "alarm", x = 0, y = 3, width = 24, height = 2,
        properties = {
          title  = "UY alarms (5)",
          alarms = local.dashboard_alarms,
        }
      },

      # --- Row 2: runs ------------------------------------------------------------------------
      {
        type = "metric", x = 0, y = 5, width = 8, height = 6,
        properties = {
          title = "Runs per night",
          view  = "timeSeries", stacked = true, region = var.aws_region, period = 86400,
          yAxis = { left = { min = 0, showUnits = false } },
          metrics = [
            ["AWS/States", "ExecutionsSucceeded", "StateMachineArn", aws_sfn_state_machine.pipeline.arn, { stat = "Sum", label = "Succeeded", color = local.ok }],
            ["AWS/States", "ExecutionsFailed", "StateMachineArn", aws_sfn_state_machine.pipeline.arn, { stat = "Sum", label = "Failed", color = local.bad }],
            ["AWS/States", "ExecutionsTimedOut", "StateMachineArn", aws_sfn_state_machine.pipeline.arn, { stat = "Sum", label = "Timed out", color = local.alt }],
            ["AWS/States", "ExecutionsAborted", "StateMachineArn", aws_sfn_state_machine.pipeline.arn, { stat = "Sum", label = "Aborted", color = local.warn }],
          ]
        }
      },
      {
        type = "metric", x = 8, y = 5, width = 8, height = 6,
        properties = {
          title = "Duration per run (vs the execution timeout)",
          view  = "timeSeries", stacked = false, region = var.aws_region, period = 86400,
          yAxis = { left = { min = 0, label = "ms", showUnits = false } },
          metrics = [
            ["AWS/States", "ExecutionTime", "StateMachineArn", aws_sfn_state_machine.pipeline.arn, { stat = "Maximum", label = "Duration", color = local.info }],
          ],
          annotations = {
            horizontal = [{ label = "Execution timeout", value = local.execution_timeout_seconds * 1000, color = local.bad }]
          }
        }
      },
      {
        type = "metric", x = 16, y = 5, width = 8, height = 6,
        properties = {
          title                = "Whole window",
          view                 = "singleValue", region = var.aws_region, period = 86400,
          setPeriodToTimeRange = true,
          metrics = [
            ["AWS/States", "ExecutionsSucceeded", "StateMachineArn", aws_sfn_state_machine.pipeline.arn, { stat = "Sum", label = "Succeeded", color = local.ok }],
            ["AWS/States", "ExecutionsFailed", "StateMachineArn", aws_sfn_state_machine.pipeline.arn, { stat = "Sum", label = "Failed", color = local.bad }],
            ["AWS/States", "ExecutionTime", "StateMachineArn", aws_sfn_state_machine.pipeline.arn, { stat = "p50", label = "p50 duration (ms)", color = local.info }],
            ["AWS/States", "ExecutionTime", "StateMachineArn", aws_sfn_state_machine.pipeline.arn, { stat = "Maximum", label = "Max duration (ms)", color = local.warn }],
          ]
        }
      },

      # --- Row 3: steps (from the execution log, trap 1 and 2) --------------------------------
      {
        type = "log", x = 0, y = 11, width = 12, height = 7,
        properties = {
          title = "Seconds per step, per run",
          view  = "table", region = var.aws_region,
          query = "${local.sfn_log_source} | filter type in [\"TaskStateEntered\", \"TaskStateExited\"] | ${local.run_from_arn} | stats min(@timestamp) as started, (max(event_timestamp) - min(event_timestamp)) / 1000 as seconds by run, details.name as step | sort started desc | limit 60"
        }
      },
      {
        type = "log", x = 12, y = 11, width = 12, height = 7,
        properties = {
          title = "GX job: billed seconds and DPU-seconds per night (timeout ${var.dq_timeout_minutes} min)",
          view  = "timeSeries", stacked = false, region = var.aws_region,
          query = "${local.sfn_log_source} | filter type = \"TaskSucceeded\" and details.output like /\"GlueVersion\"/ | parse details.output /\"ExecutionTime\":(?<billed>\\d+)/ | parse details.output /\"DPUSeconds\":(?<dpus>[\\d.]+)/ | stats max(billed) as gx_billed_seconds, max(dpus) as gx_dpu_seconds by bin(1d)"
        }
      },

      # --- Row 4: what the night found (EMF, Loteria/UY) --------------------------------------
      {
        type = "metric", x = 0, y = 18, width = 8, height = 6,
        properties = {
          title = "Fetch: requests and keys left in error",
          view  = "timeSeries", stacked = false, region = var.aws_region, period = 86400,
          yAxis = { left = { min = 0, showUnits = false } },
          metrics = [
            [local.metrics_namespace, "FetchRequests", "Environment", var.environment, { stat = "Maximum", label = "Requests to the site", color = local.info }],
            [local.metrics_namespace, "FetchErrors", "Environment", var.environment, { stat = "Maximum", label = "Keys in error (canary)", color = local.bad }],
          ]
        }
      },
      {
        type = "metric", x = 8, y = 18, width = 8, height = 6,
        properties = {
          title = "Silver: open gaps and quarantined rows",
          view  = "timeSeries", stacked = false, region = var.aws_region, period = 86400,
          yAxis = { left = { min = 0, showUnits = false } },
          metrics = [
            [local.metrics_namespace, "OpenDrawGaps", "Environment", var.environment, { stat = "Maximum", label = "Open draw gaps", color = local.warn }],
            [local.metrics_namespace, "SilverQuarantineRows", "Environment", var.environment, { stat = "Maximum", label = "Quarantined rows", color = local.bad }],
          ]
        }
      },
      {
        type = "log", x = 16, y = 18, width = 8, height = 6,
        properties = {
          title = "The four counts, per night",
          view  = "table", region = var.aws_region,
          query = "${local.emf_log_source} | filter ispresent(_aws.CloudWatchMetrics.0.Namespace) | stats max(FetchRequests) as requests, max(FetchErrors) as fetch_errors, max(OpenDrawGaps) as open_gaps, max(SilverQuarantineRows) as quarantine by bin(1d) as night | sort night desc | limit 14"
        }
      },

      # --- Row 5: the Lambdas, against their timeouts -----------------------------------------
      {
        type = "metric", x = 0, y = 24, width = 8, height = 6,
        properties = {
          title = "Fetch and silver: max duration (timeout ${aws_lambda_function.fetch.timeout} s)",
          view  = "timeSeries", stacked = false, region = var.aws_region, period = 86400,
          yAxis = { left = { min = 0, label = "ms", showUnits = false } },
          metrics = [
            ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.fetch.function_name, { stat = "Maximum", label = "fetch", color = local.info }],
            ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.silver.function_name, { stat = "Maximum", label = "silver", color = local.alt }],
          ],
          annotations = {
            horizontal = [{ label = "Timeout", value = aws_lambda_function.fetch.timeout * 1000, color = local.bad }]
          }
        }
      },
      {
        type = "metric", x = 8, y = 24, width = 8, height = 6,
        properties = {
          title = "Gold: max duration (timeout ${aws_lambda_function.gold.timeout} s)",
          view  = "timeSeries", stacked = false, region = var.aws_region, period = 86400,
          yAxis = { left = { min = 0, label = "ms", showUnits = false } },
          metrics = [
            ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.gold.function_name, { stat = "Maximum", label = "gold", color = local.ok }],
          ],
          annotations = {
            horizontal = [{ label = "Timeout", value = aws_lambda_function.gold.timeout * 1000, color = local.bad }]
          }
        }
      },
      {
        type = "metric", x = 16, y = 24, width = 8, height = 6,
        properties = {
          title = "Lambdas: errors and throttles",
          view  = "timeSeries", stacked = false, region = var.aws_region, period = 86400,
          yAxis = { left = { min = 0, showUnits = false } },
          metrics = [
            ["AWS/Lambda", "Errors", "FunctionName", aws_lambda_function.fetch.function_name, { stat = "Sum", label = "fetch errors", color = local.info }],
            ["AWS/Lambda", "Errors", "FunctionName", aws_lambda_function.silver.function_name, { stat = "Sum", label = "silver errors", color = local.alt }],
            ["AWS/Lambda", "Errors", "FunctionName", aws_lambda_function.gold.function_name, { stat = "Sum", label = "gold errors", color = local.ok }],
            ["AWS/Lambda", "Throttles", "FunctionName", aws_lambda_function.fetch.function_name, { stat = "Sum", label = "fetch throttles", color = local.mute }],
            ["AWS/Lambda", "Throttles", "FunctionName", aws_lambda_function.silver.function_name, { stat = "Sum", label = "silver throttles", color = local.mute }],
            ["AWS/Lambda", "Throttles", "FunctionName", aws_lambda_function.gold.function_name, { stat = "Sum", label = "gold throttles", color = local.mute }],
          ]
        }
      },

      # --- Row 6: Athena (lottery-uy-wg) and the manifest -------------------------------------
      {
        type = "metric", x = 0, y = 30, width = 8, height = 6,
        properties = {
          title = "Athena: largest query scan (vs the workgroup cap)",
          view  = "timeSeries", stacked = false, region = var.aws_region, period = 86400,
          yAxis = { left = { min = 0, label = "bytes", showUnits = false } },
          metrics = [
            ["AWS/Athena", "ProcessedBytes", "WorkGroup", aws_athena_workgroup.uy.name, { stat = "Maximum", label = "Largest query", color = local.info }],
          ],
          annotations = {
            horizontal = [{ label = "Scan cap per query", value = var.athena_scan_limit_bytes, color = local.bad }]
          }
        }
      },
      {
        type = "metric", x = 8, y = 30, width = 8, height = 6,
        properties = {
          title = "Athena: gold CTAS timing (avg per query)",
          view  = "timeSeries", stacked = false, region = var.aws_region, period = 86400,
          yAxis = { left = { min = 0, label = "ms", showUnits = false } },
          metrics = [
            ["AWS/Athena", "EngineExecutionTime", "WorkGroup", aws_athena_workgroup.uy.name, "QueryState", "SUCCEEDED", "QueryType", "DDL", { stat = "Average", label = "Engine", color = local.info }],
            ["AWS/Athena", "QueryQueueTime", "WorkGroup", aws_athena_workgroup.uy.name, "QueryState", "SUCCEEDED", "QueryType", "DDL", { stat = "Average", label = "Queue", color = local.warn }],
            ["AWS/Athena", "QueryPlanningTime", "WorkGroup", aws_athena_workgroup.uy.name, "QueryState", "SUCCEEDED", "QueryType", "DDL", { stat = "Average", label = "Planning", color = local.alt }],
          ]
        }
      },
      {
        type = "metric", x = 16, y = 30, width = 8, height = 6,
        properties = {
          title = "Manifest (DynamoDB): capacity consumed per night",
          view  = "timeSeries", stacked = false, region = var.aws_region, period = 86400,
          yAxis = { left = { min = 0, showUnits = false } },
          metrics = [
            ["AWS/DynamoDB", "ConsumedReadCapacityUnits", "TableName", aws_dynamodb_table.manifest.name, { stat = "Sum", label = "Read units", color = local.info }],
            ["AWS/DynamoDB", "ConsumedWriteCapacityUnits", "TableName", aws_dynamodb_table.manifest.name, { stat = "Sum", label = "Write units", color = local.warn }],
          ]
        }
      },

      # --- Row 7: when something went wrong ----------------------------------------------------
      {
        type = "log", x = 0, y = 36, width = 12, height = 6,
        properties = {
          title = "Failed, timed-out or aborted runs and failed steps",
          view  = "table", region = var.aws_region,
          query = "${local.sfn_log_source} | filter type in [\"ExecutionFailed\", \"ExecutionTimedOut\", \"ExecutionAborted\", \"TaskFailed\"] | ${local.run_from_arn} | display @timestamp, run, type, details.error, details.cause | sort @timestamp desc | limit 20"
        }
      },
      {
        type = "log", x = 12, y = 36, width = 12, height = 6,
        properties = {
          title = "Lambda errors and tracebacks",
          view  = "table", region = var.aws_region,
          query = "${local.lambda_log_source} | filter @message like /ERROR|Traceback|Task timed out/ | fields @timestamp, @log, @message | sort @timestamp desc | limit 25"
        }
      },
    ]
  })
}
