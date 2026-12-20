# PyR stateplot — R protocol 1.0: two-way ANOVA with two crossed between-unit factors (ADR-021).
#
# Usage: Rscript --vanilla two_way_anova.R <request.json>
#
# Staged CSV: unit_id, factor_a, factor_b, response (C99 hexadecimal doubles, bit-exact), one
# row per experimental unit. Model: response ~ A + B + A:B by least squares (stats::lm.fit on
# explicit model matrices). Each term's sum of squares is the increase in the residual sum of
# squares when the term's columns are removed from the reference model:
#   Type II:  A against A + B (reference A + B, A removed); B likewise; A:B against A * B.
#   Type III: every term against the full model A * B, with sum-to-zero coding (contr.sum).
# Every F uses the residual mean square of the full model. The result is written via a
# temporary file and a rename. Exit status: 0 completed, 1 analysis failed (a "failed" result
# is still written), 2 unusable request. Diagnostics are for review only.

fail_request <- function(message) {
  message("Unusable request: ", message)
  quit(save = "no", status = 2L)
}

number <- function(x) unname(as.numeric(x))

read_staged <- function(path) {
  utils::read.csv(
    path, colClasses = "character", na.strings = character(0), check.names = FALSE,
    strip.white = FALSE, encoding = "UTF-8", fileEncoding = "UTF-8"
  )
}

rss <- function(x, y) {
  fit <- stats::lm.fit(x, y)
  if (fit$rank < ncol(x)) stop("The model matrix is not of full rank: a combination of levels is empty")
  sum(fit$residuals^2)
}

# Interval for partial eta squared by inverting the noncentral F distribution of the term's F
# (as for the one-way eta squared): eta_p^2 = lambda / (lambda + df1 + df2 + 1).
partial_eta_interval <- function(f, df1, df2, conf_level) {
  tail <- (1 - conf_level) / 2
  bound <- function(prob) {
    if (stats::pf(f, df1, df2) < prob) return(0)
    upper <- max(1, f * df1)
    while (stats::pf(f, df1, df2, ncp = upper) > prob) upper <- upper * 2
    stats::uniroot(
      function(l) stats::pf(f, df1, df2, ncp = l) - prob, c(0, upper), tol = 1e-12
    )$root
  }
  lambdas <- c(bound(1 - tail), bound(tail))
  lambdas / (lambdas + df1 + df2 + 1)
}

run_analysis <- function(request) {
  settings <- request$settings
  levels_a <- as.character(settings$levels_a)
  levels_b <- as.character(settings$levels_b)
  if (length(levels_a) < 2L || length(levels_b) < 2L) stop("Each factor needs at least two levels")
  if (anyDuplicated(levels_a) > 0L || anyDuplicated(levels_b) > 0L) stop("Duplicated levels")
  alpha <- as.numeric(settings$alpha)
  if (!is.finite(alpha) || alpha <= 0 || alpha >= 1) stop("alpha must lie strictly between 0 and 1")
  conf_level <- 1 - alpha
  ss_type <- settings$sums_of_squares
  if (!ss_type %in% c("type_ii", "type_iii")) stop("Unknown sums of squares: ", ss_type)

  dat <- read_staged(request$input_data_path)
  if (!all(c("unit_id", "factor_a", "factor_b", "response") %in% names(dat))) {
    stop("Staged columns are missing")
  }
  unit <- dat$unit_id
  if (any(unit == "")) stop("Missing experimental-unit identifiers")
  if (anyDuplicated(unit) > 0L) stop("Duplicated experimental-unit identifiers: one row per unit is required")
  unknown <- c(setdiff(unique(dat$factor_a), levels_a), setdiff(unique(dat$factor_b), levels_b))
  if (length(unknown) > 0L) stop("Values not among the declared levels: ", toString(unknown))
  response <- suppressWarnings(as.numeric(dat$response))
  if (anyNA(response) || any(!is.finite(response))) stop("The response must be finite and present")
  a <- factor(dat$factor_a, levels = levels_a)
  b <- factor(dat$factor_b, levels = levels_b)
  counts <- table(a, b)
  if (any(counts < 2L)) stop("Every combination of levels needs at least two experimental units")
  constant <- tapply(response, list(a, b), function(v) all(v == v[1L]))
  if (all(constant)) stop("No variation within the combinations of levels: F is undefined")

  # Numerical centring only (as in the one-way script): sums of squares, F and p do not change
  # with a constant shift; cell means are computed from the original values.
  centring <- mean(response)
  y <- response - centring
  contrasts <- if (ss_type == "type_iii") "contr.sum" else "contr.treatment"
  cl <- list(a = contrasts, b = contrasts)
  frame <- data.frame(a = a, b = b)
  x_full <- stats::model.matrix(~ a * b, frame, contrasts.arg = cl)
  assign <- attr(x_full, "assign") # 0 intercept, 1 a, 2 b, 3 a:b
  cols <- function(keep) x_full[, assign %in% keep, drop = FALSE]
  rss_full <- rss(x_full, y)
  if (ss_type == "type_ii") {
    rss_additive <- rss(cols(c(0, 1, 2)), y)
    ss <- c(
      rss(cols(c(0, 2)), y) - rss_additive,
      rss(cols(c(0, 1)), y) - rss_additive,
      rss_additive - rss_full
    )
  } else {
    ss <- c(
      rss(cols(c(0, 2, 3)), y) - rss_full,
      rss(cols(c(0, 1, 3)), y) - rss_full,
      rss(cols(c(0, 1, 2)), y) - rss_full
    )
  }
  df_terms <- c(nlevels(a) - 1, nlevels(b) - 1, (nlevels(a) - 1) * (nlevels(b) - 1))
  df_res <- length(y) - ncol(x_full)
  if (df_res < 1) stop("No residual degrees of freedom")
  ms_res <- rss_full / df_res
  if (!(ms_res > 0)) stop("No variation within the combinations of levels: F is undefined")
  terms <- c("factor_a", "factor_b", "interaction")
  term_tests <- lapply(1:3, function(i) {
    f <- (ss[i] / df_terms[i]) / ms_res
    list(
      term = terms[i], df = df_terms[i], sum_sq = ss[i], mean_sq = ss[i] / df_terms[i],
      f = f, p_value = stats::pf(f, df_terms[i], df_res, lower.tail = FALSE)
    )
  })
  effects <- lapply(1:3, function(i) {
    bounds <- partial_eta_interval(term_tests[[i]]$f, df_terms[i], df_res, conf_level)
    list(
      term = terms[i], name = "partial_eta_squared", value = ss[i] / (ss[i] + rss_full),
      ci_lower = bounds[1L], ci_upper = bounds[2L], conf_level = conf_level,
      basis = "SS(term) / (SS(term) + SS(residual)); interval from the noncentral F distribution"
    )
  })

  cells <- list()
  for (la in levels_a) for (lb in levels_b) {
    v <- response[a == la & b == lb]
    n <- length(v)
    half <- stats::qt(1 - alpha / 2, n - 1) * stats::sd(v) / sqrt(n)
    cells[[length(cells) + 1L]] <- list(
      level_a = la, level_b = lb, n = n, mean = mean(v), sd = stats::sd(v),
      ci_lower = mean(v) - half, ci_upper = mean(v) + half, conf_level = conf_level
    )
  }

  fit_residuals <- stats::lm.fit(x_full, y)$residuals
  cell <- interaction(a, b, drop = TRUE)
  deviation <- abs(response - stats::ave(response, cell, FUN = stats::median))
  bf <- stats::anova(stats::lm(deviation ~ cell))
  # With two units in every combination both deviations from the median are equal, so the
  # within-combination variation of the deviations is zero up to rounding and F is undefined.
  bf_within <- bf[2L, "Sum Sq"]
  bf_total <- sum((deviation - mean(deviation))^2)
  bf_ok <- bf_within > 1e-10 * bf_total && is.finite(bf[1L, "F value"])
  sds <- as.numeric(tapply(response, cell, stats::sd))
  sw <- tryCatch(
    if (length(y) >= 3L && length(y) <= 5000L) stats::shapiro.test(fit_residuals) else NULL,
    error = function(e) NULL
  )
  diagnostics <- list(
    if (inherits(sw, "htest")) {
      list(
        diagnostic_id = "shapiro_wilk_residuals", label = "Shapiro-Wilk test of the residuals",
        computed = TRUE, statistic_name = "W", statistic = number(sw$statistic), df = list(),
        p_value = number(sw$p.value), note = "Review information only"
      )
    } else {
      list(
        diagnostic_id = "shapiro_wilk_residuals", label = "Shapiro-Wilk test of the residuals",
        computed = FALSE, statistic_name = NULL, statistic = NULL, df = list(), p_value = NULL,
        note = "Not computed: needs 3 to 5000 residuals that vary"
      )
    },
    if (bf_ok) {
      list(
        diagnostic_id = "brown_forsythe",
        label = "Brown-Forsythe test (ANOVA of absolute deviations from cell medians)",
        computed = TRUE, statistic_name = "F", statistic = number(bf[1L, "F value"]),
        df = list(number(bf[1L, "Df"]), number(bf[2L, "Df"])),
        p_value = number(bf[1L, "Pr(>F)"]), note = "Review information only"
      )
    } else {
      list(
        diagnostic_id = "brown_forsythe",
        label = "Brown-Forsythe test (ANOVA of absolute deviations from cell medians)",
        computed = FALSE, statistic_name = NULL, statistic = NULL, df = list(), p_value = NULL,
        note = paste(
          "Not computed: the absolute deviations do not vary within the combinations",
          "(for example, every combination has two units)"
        )
      )
    },
    list(
      diagnostic_id = "cell_sd_ratio", label = "Largest / smallest cell standard deviation",
      computed = min(sds) > 0, statistic_name = "ratio",
      statistic = if (min(sds) > 0) max(sds) / min(sds) else NULL, df = list(), p_value = NULL,
      note = if (min(sds) > 0) "Review information only" else "Not computed: a cell has zero standard deviation"
    )
  )
  list(
    status = "completed",
    model = list(
      family = "two_way_anova", formula = "response ~ A + B + A:B", fit = "stats::lm.fit",
      sums_of_squares = ss_type, contrasts = contrasts, levels_a = as.list(levels_a),
      levels_b = as.list(levels_b), conf_level = conf_level, centring = centring
    ),
    sample_information = list(
      n_total = length(y), experimental_units = length(unique(unit)),
      balanced = length(unique(as.vector(counts))) == 1L
    ),
    sums_of_squares = ss_type,
    terms = term_tests,
    residual = list(df = df_res, sum_sq = rss_full, mean_sq = ms_res),
    cell_summaries = cells,
    effect_sizes = effects,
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
  required <- c("protocol_version", "request_id", "analysis_id", "operation", "input_data_path",
                "output_path", "settings")
  absent <- setdiff(required, names(request))
  if (length(absent) > 0L) fail_request(paste("missing fields:", toString(absent)))
  if (!identical(request$protocol_version, "1.0")) fail_request("unsupported protocol version")
  if (!identical(request$operation, "two_way_anova")) fail_request("unsupported operation")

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
  result$method_id <- "two_way_anova"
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
