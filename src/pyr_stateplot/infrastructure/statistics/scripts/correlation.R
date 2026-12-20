# PyR stateplot — R protocol 1.0: Pearson and Spearman correlation (ADR-023).
#
# Usage: Rscript --vanilla correlation.R <request.json>
#
# Reads the request and the staged CSV it names (one row per experimental unit; the x and y
# columns hold C99 hexadecimal doubles so values arrive bit-exact), runs stats::cor.test,
# and for Spearman with at most SPEARMAN_EXACT_MAX_N units counts every ordering of the
# ranks for an exact p-value (exact given ties). Writes the result JSON via a temporary
# file and a rename. Exit status: 0 completed, 1 analysis failed (a result file with status
# "failed" is still written), 2 unusable request.
#
# Diagnostics are reported for review only; they never change the analysis.

fail_request <- function(message) {
  message("Unusable request: ", message)
  quit(save = "no", status = 2L)
}

number <- function(x) unname(as.numeric(x))

# Spearman's p-value is exact (every ordering counted) up to this many units (ADR-023).
# The Python side applies the same rule and checks it. R's own exact algorithm (AS 89) is
# exact up to the same size and is used as a cross-check when there are no ties.
SPEARMAN_EXACT_MAX_N <- 9L
AS89_MAX_N <- 1290L
# Approximate p-values below this are reported only as "below the limit": AS 89's series
# returns exactly 0 in the far tail, where the true p-value is not 0 (ADR-023).
APPROXIMATE_P_LIMIT <- 0.001

# Every ordering of 1..n, one per row (n! rows), built by inserting m into every position
# of the orderings of 1..(m - 1).
orderings <- function(n) {
  p <- matrix(1L, 1L, 1L)
  if (n == 1L) return(p)
  for (m in 2L:n) {
    k <- nrow(p)
    out <- matrix(0L, k * m, m)
    for (pos in seq_len(m)) {
      rows <- ((pos - 1L) * k + 1L):(pos * k)
      out[rows, ] <- cbind(
        p[, seq_len(pos - 1L), drop = FALSE], m, p[, pos - 1L + seq_len(m - pos), drop = FALSE]
      )
    }
    p <- out
  }
  p
}

# Exact two-sided p-value of Spearman's rho: the share of all n! orderings of the y ranks
# whose |rho| is at least the observed |rho|. With doubled mid-ranks (whole numbers even with
# ties) rho is a fixed linear function of T = sum(dx * dy), whose mean over orderings is
# n (n + 1)^2, so comparing |T - n (n + 1)^2| is exact.
exact_spearman_p <- function(rx, ry) {
  n <- length(rx)
  dx <- 2 * rx
  dy <- 2 * ry
  if (any(dx != round(dx)) || any(dy != round(dy))) {
    stop("exact p-value: doubled ranks are not whole numbers")
  }
  p <- orderings(n)
  if (nrow(p) != factorial(n)) stop("exact p-value: wrong number of orderings")
  centre <- n * (n + 1)^2
  t_all <- as.numeric(matrix(dy[p], nrow(p)) %*% dx)
  observed <- sum(dx * dy)
  list(p = sum(abs(t_all - centre) >= abs(observed - centre)) / nrow(p), orderings = nrow(p))
}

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

shapiro <- function(id, name, v) {
  n <- length(v)
  ok <- n >= 3L && n <= 5000L
  test <- if (ok) stats::shapiro.test(v) else NULL
  list(
    diagnostic_id = paste0("shapiro_", id), label = paste0("Shapiro–Wilk test of ", name),
    computed = ok, statistic_name = if (ok) "W" else NULL,
    statistic = if (ok) number(test$statistic) else NULL, df = list(),
    p_value = if (ok) number(test$p.value) else NULL,
    note = if (ok) {
      paste0(
        "Review information only: normal margins are necessary, not sufficient, for the ",
        "bivariate normality Pearson's test assumes"
      )
    } else {
      "Not computed: the Shapiro–Wilk test needs 3 to 5000 values"
    }
  )
}

run_analysis <- function(request) {
  if (!identical(request$operation, "correlation")) {
    stop("Unsupported operation: ", request$operation)
  }
  settings <- request$settings
  dat <- utils::read.csv(
    request$input_data_path,
    colClasses = "character", na.strings = character(0), check.names = FALSE,
    strip.white = FALSE, encoding = "UTF-8", fileEncoding = "UTF-8"
  )
  absent <- setdiff(c("unit_id", "x", "y"), names(dat))
  if (length(absent) > 0L) stop("Columns absent from the input: ", toString(absent))
  unit <- dat$unit_id
  x <- suppressWarnings(as.numeric(dat$x))
  y <- suppressWarnings(as.numeric(dat$y))
  if (any(unit == "")) stop("Missing experimental-unit identifiers")
  if (anyDuplicated(unit) > 0L) {
    stop("Duplicated experimental-unit identifiers: one row per unit is required")
  }
  if (anyNA(c(x, y)) || any(!is.finite(c(x, y)))) {
    stop("Both variables must be finite and present for every experimental unit")
  }
  n <- length(x)
  if (n < 4L) stop("At least four experimental units are required")
  if (length(unique(x)) == 1L || length(unique(y)) == 1L) {
    stop("A variable that does not vary cannot be correlated")
  }
  method <- settings$method
  alpha <- settings$alpha
  x_name <- settings$x_name
  y_name <- settings$y_name

  if (identical(method, "pearson")) {
    ct <- stats::cor.test(x, y, method = "pearson", conf.level = 1 - alpha)
    r <- number(ct$estimate)
    if (1 - abs(r) < 1e-12) {
      stop(
        "The variables are perfectly correlated (|r| = 1 within rounding); the t test is ",
        "undefined. Check that one variable is not calculated from the other"
      )
    }
    estimate <- list(
      name = "r", value = r, conf_level = 1 - alpha,
      ci_lower = number(ct$conf.int[1L]), ci_upper = number(ct$conf.int[2L]),
      ci_method = "fisher_z"
    )
    test <- list(
      statistic_name = "t", statistic = number(ct$statistic),
      df = as.integer(number(ct$parameter)), p_value = number(ct$p.value),
      p_method = "t_distribution", exact_orderings = NULL, p_less_than = NULL
    )
    r_squared <- r^2
    diagnostics <- list(shapiro("x", x_name, x), shapiro("y", y_name, y))
    cross_check <- NULL
  } else if (identical(method, "spearman")) {
    rx <- rank(x)
    ry <- rank(y)
    tied <- anyDuplicated(x) > 0L || anyDuplicated(y) > 0L
    as89 <- !tied && n < AS89_MAX_N
    ct <- stats::cor.test(x, y, method = "spearman", exact = as89)
    rho <- number(ct$estimate)
    cross_check <- NULL
    if (n <= SPEARMAN_EXACT_MAX_N) {
      exact <- exact_spearman_p(rx, ry)
      p_value <- exact$p
      p_method <- "exact_permutation"
      if (!tied) {
        # R's AS 89 is exact at this size: an independent algorithm must agree
        difference <- abs(exact$p - number(ct$p.value))
        if (difference > 1e-10) {
          stop(
            "Spearman exact p-values disagree (", signif(exact$p, 12), " against R's ",
            signif(number(ct$p.value), 12), "); no result is reported"
          )
        }
        cross_check <- list(
          engine = "stats::cor.test (AS 89, exact)", max_abs_difference = difference
        )
      }
    } else {
      exact <- NULL
      p_value <- number(ct$p.value)
      p_method <- if (as89) "edgeworth_as89" else "t_approximation"
    }
    estimate <- list(
      name = "rho", value = rho, conf_level = NULL, ci_lower = NULL, ci_upper = NULL,
      ci_method = NULL
    )
    test <- list(
      statistic_name = "S", statistic = number(ct$statistic), df = NULL, p_value = p_value,
      p_method = p_method,
      exact_orderings = if (is.null(exact)) NULL else as.integer(exact$orderings),
      p_less_than = if (is.null(exact) && p_value < APPROXIMATE_P_LIMIT) {
        APPROXIMATE_P_LIMIT
      } else {
        NULL
      }
    )
    r_squared <- NULL
    diagnostics <- list(
      list(
        diagnostic_id = "tied_values", label = "Tied values (x, y)",
        computed = TRUE, statistic_name = "ties", statistic = tied_values(x) + tied_values(y),
        df = list(), p_value = NULL,
        note = paste0(
          tied_values(x), " of ", n, " values of ", x_name, " and ", tied_values(y), " of ", n,
          " values of ", y_name, " share their value with another; tied values get their ",
          "mean rank"
        )
      )
    )
  } else {
    stop("Unknown correlation method: ", method)
  }

  list(
    status = "completed",
    model = list(
      family = "correlation", method = method, test = "stats::cor.test",
      spearman_exact_max_n = SPEARMAN_EXACT_MAX_N, cross_check = cross_check
    ),
    n_units = n,
    estimate = estimate,
    test = test,
    r_squared = r_squared,
    variable_summaries = list(summary_of(x_name, x), summary_of(y_name, y)),
    diagnostics = diagnostics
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
  result$method_id <- "correlation"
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
