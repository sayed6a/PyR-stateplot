# PyR stateplot — R protocol 1.0: descriptive statistics (ADR-024).
#
# Usage: Rscript --vanilla descriptives.R <request.json>
#
# Reads the request and the staged CSV it names (one row per independent unit and series;
# value is a C99 hexadecimal double so values arrive bit-exact, or empty when the unit has no
# value) and describes each series. No test is run. Writes the result JSON via a temporary
# file and a rename. Exit status: 0 completed, 1 analysis failed (a result file with status
# "failed" is still written), 2 unusable request.

fail_request <- function(message) {
  message("Unusable request: ", message)
  quit(save = "no", status = 2L)
}

describe <- function(label, kind, value, alpha) {
  present <- value[!is.na(value)]
  n <- length(present)
  out <- list(
    label = label, kind = kind, n = n, missing = length(value) - n,
    mean = NULL, sd = NULL, ci_lower = NULL, ci_upper = NULL, median = NULL,
    q1 = NULL, q3 = NULL, minimum = NULL, maximum = NULL
  )
  # `out[name] <- list(NULL)` keeps a field that is not given; `out$name <- NULL` drops it
  if (n >= 1L) {
    quartiles <- stats::quantile(present, c(0.25, 0.5, 0.75), type = 7L, names = FALSE)
    out$mean <- mean(present)
    out$q1 <- quartiles[[1L]]
    out$median <- quartiles[[2L]]
    out$q3 <- quartiles[[3L]]
    out$minimum <- min(present)
    out$maximum <- max(present)
  }
  if (n >= 2L) {
    out$sd <- stats::sd(present)
    half <- stats::qt(1 - alpha / 2, n - 1) * out$sd / sqrt(n)
    out$ci_lower <- out$mean - half
    out$ci_upper <- out$mean + half
  }
  numbers <- unlist(out[!(names(out) %in% c("label", "kind"))])
  if (any(!is.finite(numbers))) stop("A statistic of ", label, " is not a finite number")
  out
}

run_analysis <- function(request) {
  if (!identical(request$operation, "descriptives")) {
    stop("Unsupported operation: ", request$operation)
  }
  settings <- request$settings
  dat <- utils::read.csv(
    request$input_data_path,
    colClasses = "character", na.strings = character(0), check.names = FALSE,
    strip.white = FALSE, encoding = "UTF-8", fileEncoding = "UTF-8"
  )
  absent <- setdiff(c("unit_id", "series", "value"), names(dat))
  if (length(absent) > 0L) stop("Columns absent from the input: ", toString(absent))
  if (any(dat$unit_id == "")) stop("Missing independent-unit identifiers")
  # series are sent by number, so a label can hold any text
  index <- suppressWarnings(as.integer(dat$series))
  labels <- settings$labels
  if (anyNA(index) || any(index < 1L) || any(index > length(labels))) {
    stop("Rows of a series that was not requested")
  }
  if (anyDuplicated(data.frame(index, dat$unit_id)) > 0L) {
    stop("Duplicated unit identifiers within a series: one value per unit is required")
  }
  given <- dat$value != ""
  value <- rep(NA_real_, nrow(dat))
  value[given] <- suppressWarnings(as.numeric(dat$value[given]))
  if (any(!is.finite(value[given]))) stop("Values must be finite numbers or missing")

  list(
    status = "completed",
    model = list(
      family = "descriptives", quantile_type = 7L, sd_divisor = "n - 1",
      mean_interval = "t", conf_level = 1 - settings$alpha
    ),
    series = lapply(seq_along(labels), function(i) {
      describe(labels[[i]], settings$kinds[[i]], value[index == i], settings$alpha)
    })
  )
}

main <- function() {
  args <- commandArgs(trailingOnly = TRUE)
  if (length(args) != 1L) fail_request("expected exactly one request path")
  request <- tryCatch(
    jsonlite::fromJSON(args[[1L]], simplifyVector = TRUE),
    error = function(e) fail_request(conditionMessage(e))
  )
  required <- c(
    "protocol_version", "request_id", "analysis_id", "operation", "input_data_path",
    "output_path", "settings"
  )
  absent <- setdiff(required, names(request))
  if (length(absent) > 0L) fail_request(paste("missing fields:", toString(absent)))
  if (!identical(request$protocol_version, "1.0")) fail_request("unsupported protocol version")

  seen <- character(0)
  result <- tryCatch(
    withCallingHandlers(
      run_analysis(request),
      warning = function(w) {
        seen <<- c(seen, conditionMessage(w))
        invokeRestart("muffleWarning")
      }
    ),
    error = function(e) {
      list(status = "failed", error = list(type = class(e)[[1L]], message = conditionMessage(e)))
    }
  )
  result$protocol_version <- request$protocol_version
  result$request_id <- request$request_id
  result$analysis_id <- request$analysis_id
  result$method_id <- "descriptives"
  result$warnings <- as.list(unique(seen))
  result$environment <- list(
    engine = "R",
    r_version = paste(R.version$major, R.version$minor, sep = "."),
    r_version_string = R.version.string,
    platform = R.version$platform,
    packages = list(
      stats = as.character(utils::packageVersion("stats")),
      jsonlite = as.character(utils::packageVersion("jsonlite"))
    )
  )

  output <- request$output_path
  temporary <- paste0(output, ".tmp")
  json <- jsonlite::toJSON(
    result, auto_unbox = TRUE, digits = I(17), null = "null", na = "null", pretty = TRUE
  )
  writeLines(enc2utf8(as.character(json)), temporary, useBytes = TRUE)
  if (!file.rename(temporary, output)) {
    message("Could not move the result file into place")
    quit(save = "no", status = 3L)
  }
  quit(save = "no", status = if (identical(result$status, "failed")) 1L else 0L)
}

main()
