# PyR stateplot — R protocol 1.0: linear regression with an intercept (ADR-023).
#
# Usage: Rscript --vanilla linear_regression.R <request.json>
#
# Reads the request and the staged CSV it names (one row per experimental unit; columns
# unit_id, response, x1 .. xp hold C99 hexadecimal doubles so values arrive bit-exact) and
# fits stats::lm(response ~ x1 + ... + xp). Predictors are never selected, transformed or
# dropped: linearly dependent predictors stop the run and are named. Writes the result JSON
# via a temporary file and a rename. Exit status: 0 completed, 1 analysis failed (a result
# file with status "failed" is still written), 2 unusable request.
#
# Diagnostics are reported for review only; they never change the analysis.

fail_request <- function(message) {
  message("Unusable request: ", message)
  quit(save = "no", status = 2L)
}

number <- function(x) unname(as.numeric(x))

tied_values <- function(v) {
  counts <- table(v)
  as.integer(sum(counts[counts > 1L]))
}

summary_of <- function(name, v) {
  list(
    variable = name, n = length(v), mean = mean(v), sd = stats::sd(v),
    median = stats::median(v), minimum = min(v), maximum = max(v),
    tied_values = tied_values(v)
  )
}

# The largest value of one influence measure and the unit it belongs to. The measure is
# undefined (NaN) for a unit whose leverage is 1, which the fit passes through exactly.
largest <- function(name, values, unit, note) {
  ok <- is.finite(values)
  if (!any(ok)) {
    return(list(
      name = name, value = NULL, unit_id = NULL,
      note = "Not defined for any unit: too few residual degrees of freedom"
    ))
  }
  if (!all(ok)) {
    note <- paste0(
      note, "; undefined for ", sum(!ok), " unit(s) that the fit passes through within rounding"
    )
  }
  values[!ok] <- -Inf
  i <- which.max(values)
  list(name = name, value = number(values[i]), unit_id = unit[i], note = note)
}

shapiro_residuals <- function(residual) {
  n <- length(residual)
  test <- if (n >= 3L && n <= 5000L) {
    tryCatch(stats::shapiro.test(residual), error = function(e) NULL)
  } else {
    NULL
  }
  ok <- !is.null(test)
  list(
    diagnostic_id = "shapiro_residuals", label = "Shapiro–Wilk test of the residuals",
    computed = ok, statistic_name = if (ok) "W" else NULL,
    statistic = if (ok) number(test$statistic) else NULL, df = list(),
    p_value = if (ok) number(test$p.value) else NULL,
    note = if (ok) {
      "Review information only: it does not check linearity, equal variance or independence"
    } else {
      "Not computed: the Shapiro–Wilk test needs 3 to 5000 values that differ"
    }
  )
}

# The fitted mean of the response with its pointwise confidence interval, for drawing the
# line of a one-predictor model. Only over the observed range of the predictor. The points
# are evenly spaced and, for a positive predictor, evenly spaced on a logarithmic scale too,
# so the curve is smooth on either axis.
fitted_line <- function(fit, predictor, x, alpha) {
  low <- min(x)
  high <- max(x)
  inner <- 2:100  # the two ends are added exactly, not from rounded steps
  at <- seq(low, high, length.out = 101L)[inner]
  if (low > 0) at <- c(at, exp(seq(log(low), log(high), length.out = 101L))[inner])
  at <- sort(unique(c(low, high, at[at > low & at < high])))
  interval <- stats::predict(
    fit, newdata = data.frame(x1 = at), interval = "confidence", level = 1 - alpha
  )
  list(
    predictor = predictor, conf_level = 1 - alpha, x = at,
    estimate = number(interval[, "fit"]), ci_lower = number(interval[, "lwr"]),
    ci_upper = number(interval[, "upr"])
  )
}

run_analysis <- function(request) {
  if (!identical(request$operation, "linear_regression")) {
    stop("Unsupported operation: ", request$operation)
  }
  settings <- request$settings
  predictors <- as.character(settings$predictors)
  p <- length(predictors)
  if (p < 1L) stop("At least one predictor is required")
  dat <- utils::read.csv(
    request$input_data_path,
    colClasses = "character", na.strings = character(0), check.names = FALSE,
    strip.white = FALSE, encoding = "UTF-8", fileEncoding = "UTF-8"
  )
  x_columns <- paste0("x", seq_len(p))
  absent <- setdiff(c("unit_id", "response", x_columns), names(dat))
  if (length(absent) > 0L) stop("Columns absent from the input: ", toString(absent))
  unit <- dat$unit_id
  if (any(unit == "")) stop("Missing experimental-unit identifiers")
  if (anyDuplicated(unit) > 0L) {
    stop("Duplicated experimental-unit identifiers: one row per unit is required")
  }
  frame <- as.data.frame(
    lapply(dat[c("response", x_columns)], function(v) suppressWarnings(as.numeric(v)))
  )
  if (!all(vapply(frame, function(v) all(is.finite(v)), logical(1L)))) {
    stop("The response and every predictor must be finite and present for every unit")
  }
  n <- nrow(frame)
  if (n < p + 2L) {
    stop("At least ", p + 2L, " experimental units are required for ", p, " predictor(s)")
  }
  if (length(unique(frame$response)) == 1L) stop("The response does not vary")
  alpha <- settings$alpha

  fit <- stats::lm(stats::reformulate(x_columns, response = "response"), data = frame)
  aliased <- is.na(stats::coef(fit))
  if (any(aliased)) {
    named <- predictors[match(names(aliased)[aliased], x_columns)]
    stop(
      "Linearly dependent predictors: ", toString(named), " can be calculated from the ",
      "intercept and the other predictors (to R's tolerance of 1e-7), so the coefficients ",
      "are not unique. Choose which predictor to leave out; none is dropped automatically"
    )
  }
  residual <- number(stats::residuals(fit))
  rounding <- 1000 * .Machine$double.eps * max(abs(frame$response))
  if (sqrt(mean(residual^2)) <= rounding) {
    stop(
      "The predictors fit the response exactly, so there is no residual variation to base ",
      "standard errors on. Check that the response is not calculated from the predictors"
    )
  }
  s <- summary(fit)
  ci <- stats::confint(fit, level = 1 - alpha)
  df_residual <- as.integer(stats::df.residual(fit))
  vif <- function(j) {
    if (p < 2L) return(NULL)
    others <- stats::lm(stats::reformulate(x_columns[-j], response = x_columns[j]), data = frame)
    total <- sum((frame[[x_columns[j]]] - mean(frame[[x_columns[j]]]))^2)
    number(total / sum(stats::residuals(others)^2))
  }
  terms <- c("(Intercept)", predictors)
  coefficients <- lapply(seq_len(p + 1L), function(i) {
    row <- s$coefficients[i, ]
    list(
      term = terms[i], estimate = number(row[1L]), standard_error = number(row[2L]),
      t = number(row[3L]), df = df_residual, p_value = number(row[4L]),
      conf_level = 1 - alpha, ci_lower = number(ci[i, 1L]), ci_upper = number(ci[i, 2L]),
      vif = if (i == 1L) NULL else vif(i - 1L)
    )
  })
  f <- s$fstatistic
  leverage <- number(stats::hatvalues(fit))
  studentized <- if (df_residual >= 2L) {
    abs(suppressWarnings(number(stats::rstudent(fit))))
  } else {
    rep(NaN, n)
  }
  cook <- suppressWarnings(number(stats::cooks.distance(fit)))
  # so close to 1 that the unit's residual is only rounding error (R itself handles exactly 1)
  exact_units <- leverage > 1 - 1e-10
  studentized[exact_units] <- NaN
  cook[exact_units] <- NaN

  list(
    status = "completed",
    model = list(
      family = "linear_regression", fit = "stats::lm", intercept = TRUE,
      response = settings$response, predictors = as.list(predictors),
      multiplicity_adjustment = "none"
    ),
    n_units = n,
    coefficients = coefficients,
    fit = list(
      r_squared = number(s$r.squared), adjusted_r_squared = number(s$adj.r.squared),
      residual_standard_error = number(s$sigma), f_statistic = number(f[1L]),
      df_model = as.integer(f[2L]), df_residual = as.integer(f[3L]),
      p_value = number(stats::pf(f[1L], f[2L], f[3L], lower.tail = FALSE))
    ),
    fitted_line = if (p == 1L) fitted_line(fit, predictors, frame$x1, alpha) else NULL,
    influence = list(
      largest(
        "max_abs_studentized_residual", studentized, unit,
        "The unit furthest from the fit made without it, in standard errors"
      ),
      largest(
        "max_leverage", leverage, unit,
        paste0("The unit with the most unusual predictor values; the mean leverage is ",
               signif((p + 1) / n, 3))
      ),
      largest(
        "max_cooks_distance", cook, unit,
        "The unit whose removal would move the fitted values most"
      )
    ),
    variable_summaries = c(
      list(summary_of(settings$response, frame$response)),
      lapply(seq_len(p), function(j) summary_of(predictors[j], frame[[x_columns[j]]]))
    ),
    diagnostics = list(shapiro_residuals(residual))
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
  result$method_id <- "linear_regression"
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
