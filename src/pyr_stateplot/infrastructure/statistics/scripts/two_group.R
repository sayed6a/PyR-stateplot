# PyR stateplot — R protocol 1.0: two-group comparisons (ADR-020).
#
# Usage: Rscript --vanilla two_group.R <request.json>
#
# Operations:
#   two_sample  staged CSV unit_id, group, response (one row per experimental unit);
#               methods welch_t, student_t, mann_whitney.
#   paired      staged CSV pair_id, unit_first, unit_second, first, second (one row per pair);
#               methods paired_t, wilcoxon_signed_rank.
# Values arrive as C99 hexadecimal doubles (bit-exact). Every estimate is second level minus
# first level. The result is written to the requested path via a temporary file and a rename.
# Exit status: 0 completed, 1 analysis failed (a "failed" result is still written),
# 2 unusable request. Diagnostics are for review only; they never change the analysis.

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

as_values <- function(text, what) {
  values <- suppressWarnings(as.numeric(text))
  if (anyNA(values) || any(!is.finite(values))) stop(what, " must be finite and present")
  values
}

# Noncentrality parameters bounding a confidence interval for an observed t (inverting the
# noncentral t distribution); used for Cohen's d intervals.
ncp_interval <- function(t, df, conf_level) {
  tail <- (1 - conf_level) / 2
  f <- function(ncp, prob) stats::pt(t, df, ncp) - prob
  # f falls as ncp rises. The bracket grows outward from t in doubling steps, so pt is not
  # evaluated far into a tail where it reaches 0 or 1 (and R warns about precision).
  bound <- function(prob) {
    step <- 1
    while (f(t - step, prob) < 0 && step < 2^20) step <- 2 * step
    lo <- t - step
    step <- 1
    while (f(t + step, prob) > 0 && step < 2^20) step <- 2 * step
    stats::uniroot(f, c(lo, t + step), prob = prob, tol = 1e-12)$root
  }
  c(bound(1 - tail), bound(tail))
}

summary_of <- function(level, values, conf_level) {
  n <- length(values)
  s <- stats::sd(values)
  half <- stats::qt(1 - (1 - conf_level) / 2, n - 1) * s / sqrt(n)
  list(
    group = level, n = n, mean = mean(values), sd = s, median = stats::median(values),
    ci_lower = mean(values) - half, ci_upper = mean(values) + half, conf_level = conf_level
  )
}

shapiro_diagnostic <- function(id, label, values) {
  sw <- tryCatch(
    if (length(values) >= 3L && length(values) <= 5000L && stats::sd(values) > 0) {
      stats::shapiro.test(values)
    } else {
      NULL
    },
    error = function(e) e
  )
  if (inherits(sw, "htest")) {
    return(list(
      diagnostic_id = id, label = label, computed = TRUE, statistic_name = "W",
      statistic = number(sw$statistic), df = list(), p_value = number(sw$p.value),
      note = "Review information only"
    ))
  }
  reason <- if (inherits(sw, "error")) conditionMessage(sw) else "needs 3 to 5000 values that vary"
  list(
    diagnostic_id = id, label = label, computed = FALSE, statistic_name = NULL, statistic = NULL,
    df = list(), p_value = NULL, note = paste("Not computed:", reason)
  )
}

count_diagnostic <- function(id, label, count, note) {
  list(
    diagnostic_id = id, label = label, computed = TRUE, statistic_name = "count",
    statistic = count, df = list(), p_value = NULL, note = note
  )
}

tied_values <- function(values) {
  counts <- table(values)
  sum(counts[counts > 1L])
}

rank_p_method <- function(exact) {
  if (exact) "exact" else "normal approximation with continuity correction"
}

effect <- function(name, value, conf_level, basis, lower = NULL, upper = NULL) {
  list(name = name, value = value, ci_lower = lower, ci_upper = upper, conf_level = conf_level,
       basis = basis)
}

two_sample <- function(request, method, levels, conf_level) {
  dat <- read_staged(request$input_data_path)
  if (!all(c("unit_id", "group", "response") %in% names(dat))) stop("Staged columns are missing")
  unit <- dat$unit_id
  if (any(unit == "")) stop("Missing experimental-unit identifiers")
  if (anyDuplicated(unit) > 0L) stop("Duplicated experimental-unit identifiers: one row per unit is required")
  unknown <- setdiff(unique(dat$group), levels)
  if (length(unknown) > 0L) stop("Group values not among the declared levels: ", toString(unknown))
  response <- as_values(dat$response, "The response")
  a <- response[dat$group == levels[1L]]
  b <- response[dat$group == levels[2L]]
  if (length(a) < 2L || length(b) < 2L) stop("Each group needs at least two experimental units")
  na <- length(a)
  nb <- length(b)
  summaries <- list(summary_of(levels[1L], a, conf_level), summary_of(levels[2L], b, conf_level))
  pooled_sd <- sqrt(((na - 1) * stats::var(a) + (nb - 1) * stats::var(b)) / (na + nb - 2))
  diagnostics <- list()
  if (method %in% c("student_t", "welch_t")) {
    tt <- stats::t.test(b, a, var.equal = method == "student_t", conf.level = conf_level)
    diff <- number(tt$estimate[1L] - tt$estimate[2L])
    test <- list(
      test_name = method, statistic_name = "t", statistic = number(tt$statistic),
      df = number(tt$parameter), p_value = number(tt$p.value), p_value_method = "t distribution"
    )
    estimate <- list(
      name = "mean_difference", value = diff, ci_lower = number(tt$conf.int[1L]),
      ci_upper = number(tt$conf.int[2L]), conf_level = conf_level,
      description = paste0("mean(", levels[2L], ") - mean(", levels[1L], ")")
    )
    if (!(pooled_sd > 0)) stop("No variation within the groups: Cohen's d is undefined")
    d <- diff / pooled_sd
    if (method == "student_t") {
      df <- na + nb - 2
      bounds <- ncp_interval(number(tt$statistic), df, conf_level) * sqrt(1 / na + 1 / nb)
      correction <- exp(lgamma(df / 2) - log(sqrt(df / 2)) - lgamma((df - 1) / 2))
      effects <- list(
        effect("cohens_d", d, conf_level,
               "mean difference / pooled SD; interval from the noncentral t distribution",
               bounds[1L], bounds[2L]),
        effect("hedges_g", d * correction, conf_level,
               "Cohen's d_s times the exact small-sample correction J(df); no interval")
      )
    } else {
      effects <- list(effect(
        "cohens_d", d, conf_level,
        "mean difference / pooled SD; descriptive, no interval (it would assume equal variances)"
      ))
    }
    residuals <- c(a - mean(a), b - mean(b))
    sds <- c(stats::sd(a), stats::sd(b))
    diagnostics <- list(
      shapiro_diagnostic("shapiro_wilk_residuals", "Shapiro-Wilk test of the values minus their group mean", residuals),
      list(
        diagnostic_id = "group_sd_ratio", label = "Largest / smallest group standard deviation",
        computed = min(sds) > 0, statistic_name = "ratio",
        statistic = if (min(sds) > 0) max(sds) / min(sds) else NULL, df = list(), p_value = NULL,
        note = if (min(sds) > 0) "Review information only" else "Not computed: a group has zero standard deviation"
      )
    )
    fit <- paste0("stats::t.test(var.equal = ", if (method == "student_t") "TRUE" else "FALSE", ")")
  } else if (method == "mann_whitney") {
    ties <- length(unique(c(a, b))) < na + nb
    exact <- na < 50L && nb < 50L && !ties
    wt <- stats::wilcox.test(b, a, conf.int = TRUE, conf.level = conf_level, exact = NULL, correct = TRUE)
    w <- number(wt$statistic)
    test <- list(
      test_name = "mann_whitney", statistic_name = "W", statistic = w, df = NULL,
      p_value = number(wt$p.value), p_value_method = rank_p_method(exact)
    )
    estimate <- list(
      name = "location_shift", value = number(wt$estimate), ci_lower = number(wt$conf.int[1L]),
      ci_upper = number(wt$conf.int[2L]), conf_level = conf_level,
      description = paste0("Hodges-Lehmann shift of ", levels[2L], " relative to ", levels[1L])
    )
    effects <- list(effect(
      "rank_biserial", 2 * w / (na * nb) - 1, conf_level,
      paste0("2U / (n1 n2) - 1 with U = pairs where ", levels[2L], " is higher (ties count one half); descriptive, no interval")
    ))
    diagnostics <- list(count_diagnostic(
      "tied_values", "Values that share their value with another", tied_values(c(a, b)),
      if (ties) "Ties: the p-value and interval use the normal approximation" else "No ties"
    ))
    fit <- "stats::wilcox.test(conf.int = TRUE)"
  } else {
    stop("Unknown two-sample method: ", method)
  }
  list(
    fit = fit, test = test, estimate = estimate, summaries = summaries, effects = effects,
    diagnostics = diagnostics, difference = NULL,
    sample = list(n_total = na + nb, experimental_units = length(unique(unit)), pairs = NULL)
  )
}

paired <- function(request, method, levels, conf_level) {
  dat <- read_staged(request$input_data_path)
  needed <- c("pair_id", "unit_first", "unit_second", "first", "second")
  if (!all(needed %in% names(dat))) stop("Staged columns are missing")
  if (any(dat$pair_id == "")) stop("Missing pair identifiers")
  if (anyDuplicated(dat$pair_id) > 0L) stop("Duplicated pairs: one row per pair is required")
  first <- as_values(dat$first, "The first values")
  second <- as_values(dat$second, "The second values")
  n <- length(first)
  if (n < 2L) stop("At least two pairs are needed")
  d <- second - first
  zeros <- sum(d == 0)
  summaries <- list(summary_of(levels[1L], first, conf_level), summary_of(levels[2L], second, conf_level))
  difference <- list(n = n, mean = mean(d), sd = stats::sd(d), median = stats::median(d), zero_differences = zeros)
  if (method == "paired_t") {
    if (!(stats::sd(d) > 0)) stop("The differences do not vary: the paired t-test is undefined")
    tt <- stats::t.test(second, first, paired = TRUE, conf.level = conf_level)
    test <- list(
      test_name = "paired_t", statistic_name = "t", statistic = number(tt$statistic),
      df = number(tt$parameter), p_value = number(tt$p.value), p_value_method = "t distribution"
    )
    estimate <- list(
      name = "mean_of_differences", value = number(tt$estimate), ci_lower = number(tt$conf.int[1L]),
      ci_upper = number(tt$conf.int[2L]), conf_level = conf_level,
      description = paste0("mean of (", levels[2L], " - ", levels[1L], ") within pairs")
    )
    bounds <- ncp_interval(number(tt$statistic), n - 1, conf_level) / sqrt(n)
    effects <- list(effect(
      "cohens_dz", mean(d) / stats::sd(d), conf_level,
      "mean difference / SD of the differences; interval from the noncentral t distribution",
      bounds[1L], bounds[2L]
    ))
    diagnostics <- list(
      shapiro_diagnostic("shapiro_wilk_differences", "Shapiro-Wilk test of the within-pair differences", d)
    )
    fit <- "stats::t.test(paired = TRUE)"
  } else if (method == "wilcoxon_signed_rank") {
    nonzero <- d[d != 0]
    if (length(nonzero) == 0L) stop("Every difference is zero: the signed-rank test is undefined")
    ties <- length(unique(abs(nonzero))) < length(nonzero)
    exact <- length(nonzero) < 50L && !ties && zeros == 0L
    wt <- stats::wilcox.test(second, first, paired = TRUE, conf.int = TRUE, conf.level = conf_level,
                             exact = NULL, correct = TRUE)
    ranks <- rank(abs(nonzero))
    plus <- sum(ranks[nonzero > 0])
    minus <- sum(ranks[nonzero < 0])
    test <- list(
      test_name = "wilcoxon_signed_rank", statistic_name = "V", statistic = number(wt$statistic),
      df = NULL, p_value = number(wt$p.value), p_value_method = rank_p_method(exact)
    )
    estimate <- list(
      name = "pseudomedian", value = number(wt$estimate), ci_lower = number(wt$conf.int[1L]),
      ci_upper = number(wt$conf.int[2L]), conf_level = conf_level,
      description = paste0("pseudomedian of (", levels[2L], " - ", levels[1L], ") within pairs")
    )
    effects <- list(effect(
      "rank_biserial", (plus - minus) / (plus + minus), conf_level,
      "(T+ - T-) / (T+ + T-) over the non-zero differences; descriptive, no interval"
    ))
    diagnostics <- list(
      count_diagnostic("zero_differences", "Pairs with a zero difference (left out of the ranks)", zeros,
                       if (zeros > 0L) "Left out of the ranks, as R does; the p-value uses the normal approximation" else "None"),
      count_diagnostic("tied_values", "Non-zero differences that share their absolute value", tied_values(abs(nonzero)),
                       if (ties) "Ties: the p-value and interval use the normal approximation" else "No ties")
    )
    fit <- "stats::wilcox.test(paired = TRUE, conf.int = TRUE)"
  } else {
    stop("Unknown paired method: ", method)
  }
  list(
    fit = fit, test = test, estimate = estimate, summaries = summaries, effects = effects,
    diagnostics = diagnostics, difference = difference,
    sample = list(
      n_total = 2L * n, experimental_units = length(unique(c(dat$unit_first, dat$unit_second))), pairs = n
    )
  )
}

run_analysis <- function(request) {
  settings <- request$settings
  method <- settings$method
  levels <- as.character(settings$levels)
  if (length(levels) != 2L || anyDuplicated(levels) > 0L) stop("Exactly two distinct levels are required")
  alpha <- as.numeric(settings$alpha)
  if (!is.finite(alpha) || alpha <= 0 || alpha >= 1) stop("alpha must lie strictly between 0 and 1")
  conf_level <- 1 - alpha
  part <- switch(
    request$operation,
    two_sample = two_sample(request, method, levels, conf_level),
    paired = paired(request, method, levels, conf_level),
    stop("Unsupported operation: ", request$operation)
  )
  list(
    status = "completed",
    model = list(
      family = "two_group_comparison", operation = request$operation, method = method,
      fit = part$fit, levels = as.list(levels), conf_level = conf_level, alternative = "two_sided"
    ),
    sample_information = part$sample,
    test = part$test,
    estimate = part$estimate,
    group_summaries = part$summaries,
    difference_summary = part$difference,
    effect_sizes = part$effects,
    diagnostics = part$diagnostics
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
  result$method_id <- request$settings$method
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
