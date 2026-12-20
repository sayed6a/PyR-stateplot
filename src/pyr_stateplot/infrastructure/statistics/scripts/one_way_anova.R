# PyR stateplot — R protocol 1.0: one-way ANOVA with Tukey HSD, Games-Howell or Dunnett
# (ADR-009, ADR-012, ADR-022).
#
# Usage: Rscript --vanilla one_way_anova.R <request.json>
#
# Reads the request, the staged CSV it names (one row per experimental unit; the
# response column holds C99 hexadecimal doubles so values arrive bit-exact), fits
# stats::aov(response ~ group) and stats::TukeyHSD, and writes the result JSON to
# the requested output path via a temporary file and a rename. Nothing is written
# to stdout as protocol output. Exit status: 0 completed, 1 analysis failed (a
# result file with status "failed" is still written), 2 unusable request.
#
# Diagnostics are reported for review only; they never change the analysis.

fail_request <- function(message) {
  message("Unusable request: ", message)
  quit(save = "no", status = 2L)
}

number <- function(x) unname(as.numeric(x))

# Pairwise index in the TukeyHSD order: pairs (col, row) of the lower triangle, i.e.
# group_a = levels[col], group_b = levels[row], estimate = mean(group_b) - mean(group_a).
pair_index <- function(k) which(lower.tri(matrix(0, k, k)), arr.ind = TRUE)

# Games-Howell (Games & Howell 1976): Welch-type standard error and degrees of freedom
# for each pair, studentized range with k groups for the family-wise adjustment.
games_howell <- function(response, g, conf_level) {
  lv <- levels(g)
  k <- length(lv)
  n <- as.numeric(tapply(response, g, length))
  m <- as.numeric(tapply(response, g, mean))
  v <- as.numeric(tapply(response, g, stats::var))
  idx <- pair_index(k)
  lapply(seq_len(nrow(idx)), function(r) {
    a <- idx[r, "col"]
    b <- idx[r, "row"]
    va <- v[a] / n[a]
    vb <- v[b] / n[b]
    estimate <- m[b] - m[a]
    se <- sqrt((va + vb) / 2)
    df <- (va + vb)^2 / (va^2 / (n[a] - 1) + vb^2 / (n[b] - 1))
    if (df < 2) { # ptukey and qtukey are not defined below 2 df
      stop(
        "Games-Howell cannot be computed for ", lv[b], " and ", lv[a], ": too few units ",
        "(fewer than 2 effective degrees of freedom). Add units or choose the ",
        "equal-variance analysis"
      )
    }
    critical <- stats::qtukey(conf_level, k, df)
    list(
      group_a = lv[a], group_b = lv[b], estimate = estimate,
      ci_lower = estimate - critical * se, ci_upper = estimate + critical * se,
      p_adjusted = stats::ptukey(abs(estimate) / se, k, df, lower.tail = FALSE),
      conf_level = conf_level, df = df
    )
  })
}

# Dunnett (1955): each treatment mean against the control mean (the first level), pooled
# variance on N - k df, two-sided or one-sided as requested, simultaneous over the k - 1
# comparisons. With
# independent groups the statistics T_i = (mean_i - mean_0) / (s sqrt(1/n_i + 1/n_0))
# have correlations lambda_i lambda_j with lambda_i = sqrt(n_i / (n_i + n_0)), so
# T_i = (lambda_i Z + sqrt(1 - lambda_i^2) Z_i) / S with independent standard normals Z,
# Z_i and S = sqrt(chi^2_df / df). Given Z = z and S = s the events |T_i| < t are
# independent, which reduces the multivariate t probability to a double integral that
# stats::integrate evaluates deterministically. ADR-022 records the method and its checks.
DUNNETT_REL_TOL <- 1e-10
DUNNETT_CHECK_ABSEPS <- 1e-4
DUNNETT_CHECK_SEED <- 20261213L

# P(max_i |T_i| >= t): the adjusted two-sided p-value at t, and 1 - coverage at a
# critical value t. The inner integrand is 1 - prod_i P(|T_i| < t | z, s), formed with
# log1p and expm1 so that small probabilities keep their relative accuracy; it is
# symmetric in z, so the z integral is taken over [0, Inf) and doubled.
dunnett_exceedance <- function(t, lambda, df) {
  r <- sqrt(1 - lambda^2)
  slope <- lambda / r
  d <- length(lambda)
  given_s <- function(s) {
    shift <- matrix(t * s / r, nrow = 1L)
    f <- function(z) {
      a <- outer(z, slope)
      sh <- shift[rep(1L, length(z)), , drop = FALSE]
      q <- pmin(stats::pnorm(-a - sh) + stats::pnorm(a - sh), 1)
      -expm1(rowSums(log1p(-q))) * stats::dnorm(z)
    }
    2 * stats::integrate(
      f, 0, Inf, rel.tol = DUNNETT_REL_TOL, abs.tol = 0, subdivisions = 1000L
    )$value
  }
  # density of S = sqrt(chi^2_df / df), on the log scale
  log_density <- function(s) {
    log(2) + (df / 2) * log(df / 2) - lgamma(df / 2) + (df - 1) * log(s) - df * s^2 / 2
  }
  g <- function(s) {
    vapply(s, function(x) if (x <= 0) 0 else given_s(x) * exp(log_density(x)), numeric(1))
  }
  # split where s^(df-1) exp(-(df + t^2) s^2 / 2) peaks: at large df the density of S is
  # a narrow spike near 1 that one integral over [0, Inf) misses (it returns 0 at df 1e7)
  peak <- sqrt(max(df - 1, 0.5) / (df + t^2))
  total <- stats::integrate(g, 0, peak, rel.tol = DUNNETT_REL_TOL, abs.tol = 0,
                            subdivisions = 1000L)$value +
    stats::integrate(g, peak, Inf, rel.tol = DUNNETT_REL_TOL, abs.tol = 0,
                     subdivisions = 1000L)$value
  min(1, max(0, total))
}

# One-sided: P(max_i T_i >= u), the adjusted p-value of a statistic u oriented in the
# tested direction, and 1 - coverage of one-sided limits at u. Given the shared control term
# z and S = s, T_i >= u when lambda_i z + r_i Y_i >= u s, with probability
# q_i = pnorm((lambda_i z - u s) / r_i); the integrand is 1 - prod(1 - q_i) as above. Not
# symmetric in z, so the z integral covers the whole line, split at 0.
dunnett_exceedance_one_sided <- function(u, lambda, df) {
  r <- sqrt(1 - lambda^2)
  given_s <- function(s) {
    f <- function(z) {
      q <- stats::pnorm(outer(z, lambda / r) - matrix(u * s / r, length(z), length(r),
                                                    byrow = TRUE))
      -expm1(rowSums(log1p(-pmin(q, 1)))) * stats::dnorm(z)
    }
    stats::integrate(f, -Inf, 0, rel.tol = DUNNETT_REL_TOL, abs.tol = 0,
                     subdivisions = 1000L)$value +
      stats::integrate(f, 0, Inf, rel.tol = DUNNETT_REL_TOL, abs.tol = 0,
                       subdivisions = 1000L)$value
  }
  log_density <- function(s) {
    log(2) + (df / 2) * log(df / 2) - lgamma(df / 2) + (df - 1) * log(s) - df * s^2 / 2
  }
  g <- function(s) {
    vapply(s, function(x) if (x <= 0) 0 else given_s(x) * exp(log_density(x)), numeric(1))
  }
  # the same split as the two-sided integral: at large df the density of S is a narrow spike
  peak <- sqrt(max(df - 1, 0.5) / (df + u^2))
  total <- stats::integrate(g, 0, peak, rel.tol = DUNNETT_REL_TOL, abs.tol = 0,
                            subdivisions = 1000L)$value +
    stats::integrate(g, peak, Inf, rel.tol = DUNNETT_REL_TOL, abs.tol = 0,
                     subdivisions = 1000L)$value
  min(1, max(0, total))
}

dunnett <- function(response, g, ms_within, df_within, conf_level, alternative) {
  lv <- levels(g)
  k <- length(lv)
  d <- k - 1L
  n <- as.numeric(table(g))
  m <- as.numeric(tapply(response, g, mean))
  alpha <- 1 - conf_level
  lambda <- sqrt(n[-1L] / (n[-1L] + n[1L]))
  se <- sqrt(ms_within * (1 / n[-1L] + 1 / n[1L]))
  estimate <- m[-1L] - m[1L]
  statistic <- estimate / se
  two_sided <- alternative == "two_sided"
  # statistics oriented so that large values favour the tested direction
  oriented <- if (alternative == "less") -statistic else statistic
  exceed <- if (two_sided) {
    function(x) dunnett_exceedance(x, lambda, df_within)
  } else {
    function(x) dunnett_exceedance_one_sided(x, lambda, df_within)
  }
  tail <- if (two_sided) alpha / 2 else alpha
  if (d == 1L) {
    # one comparison: the two-sample t-test with the pooled variance, exactly
    p <- if (two_sided) {
      2 * stats::pt(-abs(statistic), df_within)
    } else {
      stats::pt(oriented, df_within, lower.tail = FALSE)
    }
    critical <- stats::qt(1 - tail, df_within)
  } else {
    p <- vapply(if (two_sided) abs(statistic) else oriented, exceed, numeric(1))
    # bracketed by the unadjusted and the Bonferroni critical values
    low <- stats::qt(1 - tail, df_within)
    high <- stats::qt(1 - tail / d, df_within)
    critical <- stats::uniroot(function(x) exceed(x) - alpha, c(low, high), tol = 1e-10)$root
  }

  # Cross-check with mvtnorm's multivariate t probabilities (Genz-Bretz quasi-Monte
  # Carlo, a different algorithm). A disagreement beyond three times mvtnorm's own error
  # estimate stops the analysis: neither number is then trusted.
  if (!requireNamespace("mvtnorm", quietly = TRUE)) {
    stop("Dunnett's test needs the R package mvtnorm for its cross-check; it is not installed")
  }
  corr <- outer(lambda, lambda)
  diag(corr) <- 1
  set.seed(DUNNETT_CHECK_SEED)
  algorithm <- mvtnorm::GenzBretz(maxpts = 1e6, abseps = DUNNETT_CHECK_ABSEPS, releps = 0)
  check_one <- function(t) {
    inside <- mvtnorm::pmvt(
      lower = if (two_sided) rep(-t, d) else rep(-Inf, d), upper = rep(t, d),
      df = df_within, corr = corr, algorithm = algorithm
    )
    c(value = 1 - as.numeric(inside), error = as.numeric(attr(inside, "error")))
  }
  checks <- rbind(
    t(vapply(if (two_sided) abs(statistic) else oriented, check_one, numeric(2))),
    check_one(critical)
  )
  ours <- c(p, alpha)
  difference <- abs(ours - checks[, "value"])
  allowed <- 3 * checks[, "error"] + 1e-6
  if (any(!is.finite(difference)) || any(difference > allowed)) {
    worst <- which.max(difference - allowed)
    stop(
      "Dunnett probabilities disagree with mvtnorm's independent calculation (",
      signif(ours[worst], 8), " against ", signif(checks[worst, "value"], 8),
      ", allowed difference ", signif(allowed[worst], 3), "); no result is reported"
    )
  }

  comparisons <- lapply(seq_len(d), function(i) {
    list(
      group_a = lv[1L], group_b = lv[i + 1L], estimate = estimate[i],
      # one-sided limits: the open side is null (no limit), never an infinite number
      ci_lower = if (alternative == "less") NULL else estimate[i] - critical * se[i],
      ci_upper = if (alternative == "greater") NULL else estimate[i] + critical * se[i],
      p_adjusted = min(1, p[i]), conf_level = conf_level, df = df_within
    )
  })
  details <- list(
    control = lv[1L],
    alternative = alternative,
    critical_value = critical,
    statistics = as.list(unname(statistic)),
    probability_method = paste0(
      "product-correlation double integral (stats::integrate, rel.tol ",
      format(DUNNETT_REL_TOL), ")"
    ),
    cross_check = list(
      engine = "mvtnorm::pmvt",
      mvtnorm_version = utils::packageDescription("mvtnorm", fields = "Version"),
      algorithm = paste0("GenzBretz(maxpts = 1e6, abseps = ", DUNNETT_CHECK_ABSEPS, ")"),
      seed = DUNNETT_CHECK_SEED,
      max_abs_difference = max(difference),
      max_error_estimate = max(checks[, "error"])
    )
  )
  list(comparisons = comparisons, details = details)
}

# Confidence interval for eta squared by inverting the noncentral F distribution of the
# classical F statistic (Steiger 2004): eta^2 = lambda / (lambda + N), N = df1 + df2 + 1.
eta_squared_interval <- function(f, df1, df2, conf_level) {
  tail <- (1 - conf_level) / 2
  bound <- function(prob) {
    if (stats::pf(f, df1, df2) < prob) return(0)
    upper <- max(1, f * df1)
    while (stats::pf(f, df1, df2, ncp = upper) > prob) upper <- upper * 2
    stats::uniroot(
      function(l) stats::pf(f, df1, df2, ncp = l) - prob, c(0, upper), tol = 1e-12
    )$root
  }
  n_total <- df1 + df2 + 1
  lambdas <- c(bound(1 - tail), bound(tail))
  lambdas / (lambdas + n_total)
}

run_analysis <- function(request) {
  if (!identical(request$operation, "one_way_anova")) {
    stop("Unsupported operation: ", request$operation)
  }
  columns <- request$columns
  settings <- request$settings
  dat <- utils::read.csv(
    request$input_data_path,
    colClasses = "character", na.strings = character(0), check.names = FALSE,
    strip.white = FALSE, encoding = "UTF-8", fileEncoding = "UTF-8"
  )
  needed <- c(columns$unit_id, columns$group, columns$response)
  absent <- setdiff(needed, names(dat))
  if (length(absent) > 0L) stop("Mapped columns absent from the input: ", toString(absent))

  unit <- dat[[columns$unit_id]]
  group <- dat[[columns$group]]
  response <- suppressWarnings(as.numeric(dat[[columns$response]]))
  if (any(unit == "")) stop("Missing experimental-unit identifiers")
  if (anyDuplicated(unit) > 0L) {
    stop("Duplicated experimental-unit identifiers: one row per unit is required")
  }
  if (any(group == "")) stop("Missing group values")
  if (anyNA(response) || any(!is.finite(response))) {
    stop("The response must be finite and present for every experimental unit")
  }
  levels <- as.character(settings$levels)
  if (length(levels) < 2L || anyDuplicated(levels) > 0L) stop("At least two distinct levels are required")
  unknown <- setdiff(unique(group), levels)
  if (length(unknown) > 0L) stop("Group values not among the declared levels: ", toString(unknown))
  g <- factor(group, levels = levels)
  counts <- table(g)
  if (any(counts == 0L)) stop("Empty group(s): ", toString(names(counts)[counts == 0L]))
  if (any(counts < 2L)) {
    stop("Each group needs at least two experimental units: ", toString(names(counts)[counts < 2L]))
  }
  alpha <- as.numeric(settings$alpha)
  if (!is.finite(alpha) || alpha <= 0 || alpha >= 1) stop("alpha must lie strictly between 0 and 1")
  conf_level <- 1 - alpha
  variance_model <- if (is.null(settings$variance_model)) "equal" else settings$variance_model
  if (!variance_model %in% c("equal", "welch")) stop("Unknown variance model: ", variance_model)
  posthoc_id <- if (is.null(settings$posthoc)) "tukey_hsd" else settings$posthoc
  allowed_posthoc <- if (variance_model == "equal") c("tukey_hsd", "dunnett") else "games_howell"
  if (!posthoc_id %in% allowed_posthoc) {
    stop("The comparison procedure ", posthoc_id, " does not suit the variance model")
  }
  if (posthoc_id == "dunnett" && !identical(settings$reference_level, levels[[1L]])) {
    stop("Dunnett's test needs the control as the first level")
  }
  alternative <- if (is.null(settings$alternative)) "two_sided" else settings$alternative
  if (!alternative %in% c("two_sided", "greater", "less")) {
    stop("Unknown comparison direction: ", alternative)
  }
  if (alternative != "two_sided" && posthoc_id != "dunnett") {
    stop("Only Dunnett's comparisons can be one-sided")
  }

  # Exact check on the data, not on the fitted mean square, which rounding can leave
  # a tiny positive number when every group is constant.
  within_sd <- tapply(response, g, stats::sd)
  if (all(within_sd == 0)) stop("No within-group variation: the F statistic is undefined")
  if (variance_model == "welch" && any(within_sd == 0)) {
    stop(
      "Welch's test needs variation within every group; no variation in: ",
      toString(names(within_sd)[within_sd == 0])
    )
  }
  # Numerical centring only: the model is fitted to response - mean(response). Sums of
  # squares, F, p, Tukey differences and intervals, residuals and SDs do not change with
  # a constant shift, but data with many constant leading digits (NIST StRD SmLs07-09)
  # lose accuracy without it. Subtraction is exact for values within a factor of two of
  # the shift (Sterbenz). Group means are computed from the original values.
  centring <- mean(response)
  if (!is.finite(centring)) centring <- 0
  centred <- response - centring
  fit <- stats::aov(centred ~ g)
  tab <- summary(fit)[[1L]]

  k <- nlevels(g)
  idx <- pair_index(k)
  dunnett_details <- NULL
  if (posthoc_id == "dunnett") {
    run <- dunnett(
      response, g, number(tab[2L, "Mean Sq"]), number(tab[2L, "Df"]), conf_level, alternative
    )
    comparisons <- run$comparisons
    dunnett_details <- run$details
    test <- list(
      test_name = "classical_f",
      statistic = number(tab[1L, "F value"]),
      df_numerator = number(tab[1L, "Df"]),
      df_denominator = number(tab[2L, "Df"]),
      p_value = number(tab[1L, "Pr(>F)"])
    )
    posthoc <- "Dunnett"
  } else if (variance_model == "equal") {
    tk <- stats::TukeyHSD(fit, "g", conf.level = conf_level)$g
    expected <- paste(levels(g)[idx[, "row"]], levels(g)[idx[, "col"]], sep = "-")
    if (!identical(rownames(tk), expected)) stop("Unexpected TukeyHSD contrast order")
    comparisons <- lapply(seq_len(nrow(tk)), function(i) {
      list(
        group_a = levels(g)[idx[i, "col"]],
        group_b = levels(g)[idx[i, "row"]],
        estimate = number(tk[i, "diff"]),
        ci_lower = number(tk[i, "lwr"]),
        ci_upper = number(tk[i, "upr"]),
        p_adjusted = number(tk[i, "p adj"]),
        conf_level = conf_level,
        df = number(tab[2L, "Df"])
      )
    })
    test <- list(
      test_name = "classical_f",
      statistic = number(tab[1L, "F value"]),
      df_numerator = number(tab[1L, "Df"]),
      df_denominator = number(tab[2L, "Df"]),
      p_value = number(tab[1L, "Pr(>F)"])
    )
    posthoc <- "stats::TukeyHSD"
  } else {
    welch <- stats::oneway.test(centred ~ g, var.equal = FALSE)
    comparisons <- games_howell(response, g, conf_level)
    test <- list(
      test_name = "welch_f",
      statistic = number(welch$statistic),
      df_numerator = number(welch$parameter[1L]),
      df_denominator = number(welch$parameter[2L]),
      p_value = number(welch$p.value)
    )
    posthoc <- "Games-Howell"
  }
  ss_between <- number(tab[1L, "Sum Sq"])
  ss_within <- number(tab[2L, "Sum Sq"])
  ms_within <- number(tab[2L, "Mean Sq"])
  df_between <- number(tab[1L, "Df"])
  # The noncentral-F interval assumes equal variances, so it is not given with Welch's test.
  eta_interval <- if (variance_model == "equal") {
    eta_squared_interval(number(tab[1L, "F value"]), df_between, number(tab[2L, "Df"]), conf_level)
  } else {
    NULL
  }
  eta_basis <- if (variance_model == "equal") {
    "sums of squares; interval from the noncentral F distribution"
  } else {
    "sums of squares; descriptive, no interval (it would assume equal variances)"
  }
  effect_sizes <- list(
    list(
      name = "eta_squared", value = ss_between / (ss_between + ss_within),
      ci_lower = eta_interval[1L], ci_upper = eta_interval[2L], conf_level = conf_level,
      basis = eta_basis
    ),
    list(
      name = "omega_squared",
      value = (ss_between - df_between * ms_within) / (ss_between + ss_within + ms_within),
      ci_lower = NULL, ci_upper = NULL, conf_level = conf_level,
      basis = "sums of squares (less biased than eta squared); no interval computed"
    )
  )
  # Interval for each group's own mean: Student's t with that group's SD and n - 1 df.
  # It assumes neither equal variances nor is it adjusted for the number of groups; graphs
  # draw it and state so. Comparisons between groups use the adjusted intervals above.
  summaries <- lapply(levels(g), function(level) {
    values <- response[g == level]
    n <- length(values)
    s <- stats::sd(values)
    half <- stats::qt(1 - (1 - conf_level) / 2, n - 1) * s / sqrt(n)
    list(
      group = level, n = n, mean = mean(values), sd = s,
      ci_lower = mean(values) - half, ci_upper = mean(values) + half, conf_level = conf_level
    )
  })

  residuals <- stats::residuals(fit)
  shapiro <- tryCatch(
    if (length(residuals) >= 3L && length(residuals) <= 5000L) stats::shapiro.test(residuals) else NULL,
    error = function(e) e
  )
  shapiro_diagnostic <- if (inherits(shapiro, "htest")) {
    list(
      diagnostic_id = "shapiro_wilk_residuals", label = "Shapiro-Wilk test of the model residuals",
      computed = TRUE, statistic_name = "W", statistic = number(shapiro$statistic), df = list(),
      p_value = number(shapiro$p.value), note = "Review information only"
    )
  } else {
    reason <- if (inherits(shapiro, "error")) conditionMessage(shapiro) else "needs 3 to 5000 residuals"
    list(
      diagnostic_id = "shapiro_wilk_residuals", label = "Shapiro-Wilk test of the model residuals",
      computed = FALSE, statistic_name = NULL, statistic = NULL, df = list(), p_value = NULL,
      note = paste("Not computed:", reason)
    )
  }
  deviations <- abs(response - stats::ave(response, g, FUN = stats::median))
  bf <- stats::anova(stats::lm(deviations ~ g))
  # With two units in every group both deviations from the median are equal, so the
  # within-group variation of the deviations is zero up to rounding and F is undefined.
  bf_ok <- bf[2L, "Sum Sq"] > 1e-10 * sum((deviations - mean(deviations))^2) &&
    is.finite(bf[1L, "F value"])
  sds <- vapply(summaries, function(s) s$sd, numeric(1))
  ratio <- if (min(sds) > 0) max(sds) / min(sds) else NULL
  diagnostics <- list(
    shapiro_diagnostic,
    if (bf_ok) {
      list(
        diagnostic_id = "brown_forsythe",
        label = "Brown-Forsythe test (ANOVA of absolute deviations from group medians)",
        computed = TRUE, statistic_name = "F", statistic = number(bf[1L, "F value"]),
        df = list(number(bf[1L, "Df"]), number(bf[2L, "Df"])),
        p_value = number(bf[1L, "Pr(>F)"]), note = "Review information only"
      )
    } else {
      list(
        diagnostic_id = "brown_forsythe",
        label = "Brown-Forsythe test (ANOVA of absolute deviations from group medians)",
        computed = FALSE, statistic_name = NULL, statistic = NULL, df = list(), p_value = NULL,
        note = paste(
          "Not computed: the absolute deviations do not vary within the groups",
          "(for example, every group has two units)"
        )
      )
    },
    list(
      diagnostic_id = "group_sd_ratio", label = "Largest / smallest group standard deviation",
      computed = !is.null(ratio), statistic_name = "ratio", statistic = ratio, df = list(),
      p_value = NULL,
      note = if (is.null(ratio)) "Not computed: a group has zero standard deviation" else "Review information only"
    )
  )

  list(
    status = "completed",
    model = list(
      formula = "response ~ group",
      fit = if (variance_model == "equal") "stats::aov" else "stats::oneway.test",
      posthoc = posthoc,
      variance_model = variance_model, levels = as.list(levels(g)), conf_level = conf_level,
      centring = centring, dunnett = dunnett_details
    ),
    sample_information = list(
      n_total = length(response), experimental_units = length(unique(unit)), group_count = k
    ),
    test = c(
      list(statistic_name = "F"),
      test,
      list(
        sum_sq_between = ss_between,
        sum_sq_within = ss_within,
        mean_sq_between = number(tab[1L, "Mean Sq"]),
        mean_sq_within = ms_within
      )
    ),
    effect_sizes = effect_sizes,
    group_summaries = summaries,
    comparisons = comparisons,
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
    "output_path", "columns", "settings"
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
  result$method_id <- "one_way_anova"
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
  if (identical(request$settings$posthoc, "dunnett") &&
      requireNamespace("mvtnorm", quietly = TRUE)) {
    result$environment$packages$mvtnorm <- utils::packageDescription("mvtnorm", fields = "Version")
  }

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
