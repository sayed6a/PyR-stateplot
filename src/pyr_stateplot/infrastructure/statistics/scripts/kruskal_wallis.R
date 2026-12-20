# PyR stateplot — R protocol 1.0: Kruskal-Wallis test with Dunn's comparisons (ADR-022).
#
# Usage: Rscript --vanilla kruskal_wallis.R <request.json>
#
# Reads the request and the staged CSV it names (one row per experimental unit; the
# response column holds C99 hexadecimal doubles so values arrive bit-exact), runs
# stats::kruskal.test, the exact permutation p-value when the group sizes allow at most
# EXACT_MAX_ASSIGNMENTS assignments (exact_kruskal_p), Dunn's z for every pair of groups from the joint ranking with the
# tie-corrected variance, and Holm's adjustment (stats::p.adjust), and writes the result
# JSON via a temporary file and a rename. Exit status: 0 completed, 1 analysis failed (a
# result file with status "failed" is still written), 2 unusable request.
#
# Diagnostics are reported for review only; they never change the analysis.

fail_request <- function(message) {
  message("Unusable request: ", message)
  quit(save = "no", status = 2L)
}

number <- function(x) unname(as.numeric(x))

# The exact p-value is computed when N! / prod(n_i!) is at most this (ADR-022); the rule
# depends only on the group sizes. The Python side applies the same rule and checks it.
EXACT_MAX_ASSIGNMENTS <- 1e7

gcd <- function(a, b) if (b == 0) a else gcd(b, a %% b)

# N! / prod(n_i!), exact in double precision up to 2^53 (and well beyond the limit above).
count_assignments <- function(n) prod(choose(cumsum(n), n))

# Exact p-value of the Kruskal-Wallis test: the share of all N! / prod(n_i!) assignments of
# the observed (mean) ranks to groups of sizes n whose H is at least the observed H. H
# increases with sum_i R_i^2 / n_i (N and the tie correction are the same for every
# assignment), and with doubled ranks d = 2 * rank (whole numbers even for mean ranks) the
# statistic sum_i D_i^2 * (L / n_i), L = lcm(n), is a whole number, so the comparison with
# the observed value is exact. The distribution of the group rank sums is built by dynamic
# programming over the ranks: a state holds the counts and rank sums of the first k - 1
# groups (the last group's follow), with the number of ways to reach it.
exact_kruskal_p <- function(d, g) {
  n <- as.numeric(table(g))
  k <- length(n)
  total <- sum(d)
  lcm <- Reduce(function(a, b) a * b / gcd(a, b), n)
  weight <- lcm / n
  observed <- sum(as.numeric(tapply(d, g, sum))^2 * weight)
  if (total^2 * max(weight) >= 2^53) stop("exact p-value: statistic too large to be exact")
  radix_c <- n[-k] + 1
  radix_s <- total + 1
  if (prod(radix_c) * radix_s^(k - 1) >= 2^53) stop("exact p-value: state key too large")
  key_of <- function(cm, sm) {
    key <- 0
    for (j in seq_len(k - 1L)) key <- key * radix_c[j] + cm[, j]
    for (j in seq_len(k - 1L)) key <- key * radix_s + sm[, j]
    key
  }
  cm <- matrix(0, 1L, k - 1L)
  sm <- matrix(0, 1L, k - 1L)
  ways <- 1
  placed <- 0
  for (r in d) {
    parts_c <- vector("list", k)
    parts_s <- vector("list", k)
    parts_w <- vector("list", k)
    last <- placed - rowSums(cm) < n[k]
    parts_c[[k]] <- cm[last, , drop = FALSE]
    parts_s[[k]] <- sm[last, , drop = FALSE]
    parts_w[[k]] <- ways[last]
    for (j in seq_len(k - 1L)) {
      open <- cm[, j] < n[j]
      cj <- cm[open, , drop = FALSE]
      sj <- sm[open, , drop = FALSE]
      cj[, j] <- cj[, j] + 1
      sj[, j] <- sj[, j] + r
      parts_c[[j]] <- cj
      parts_s[[j]] <- sj
      parts_w[[j]] <- ways[open]
    }
    cm <- do.call(rbind, parts_c)
    sm <- do.call(rbind, parts_s)
    ways <- unlist(parts_w)
    key <- key_of(cm, sm)
    first <- !duplicated(key)
    ways <- as.numeric(rowsum(ways, key, reorder = FALSE))
    cm <- cm[first, , drop = FALSE]
    sm <- sm[first, , drop = FALSE]
    placed <- placed + 1
  }
  sums <- cbind(sm, total - rowSums(sm))
  statistic <- as.numeric(sums^2 %*% weight)
  enumerated <- sum(ways)
  if (enumerated != count_assignments(n)) {
    stop("exact p-value: enumerated ", enumerated, " assignments, expected ", count_assignments(n))
  }
  list(p = sum(ways[statistic >= observed]) / enumerated, assignments = enumerated)
}

# Pairs in the order (levels[j], levels[i]) for j < i, as for Tukey HSD.
pair_index <- function(k) which(lower.tri(matrix(0, k, k)), arr.ind = TRUE)

run_analysis <- function(request) {
  if (!identical(request$operation, "kruskal_wallis")) {
    stop("Unsupported operation: ", request$operation)
  }
  settings <- request$settings
  dat <- utils::read.csv(
    request$input_data_path,
    colClasses = "character", na.strings = character(0), check.names = FALSE,
    strip.white = FALSE, encoding = "UTF-8", fileEncoding = "UTF-8"
  )
  absent <- setdiff(c("unit_id", "group", "response"), names(dat))
  if (length(absent) > 0L) stop("Columns absent from the input: ", toString(absent))
  unit <- dat$unit_id
  group <- dat$group
  response <- suppressWarnings(as.numeric(dat$response))
  if (any(unit == "")) stop("Missing experimental-unit identifiers")
  if (anyDuplicated(unit) > 0L) {
    stop("Duplicated experimental-unit identifiers: one row per unit is required")
  }
  if (any(group == "")) stop("Missing group values")
  if (anyNA(response) || any(!is.finite(response))) {
    stop("The response must be finite and present for every experimental unit")
  }
  levels <- as.character(settings$levels)
  if (length(levels) < 3L || anyDuplicated(levels) > 0L) {
    stop("At least three distinct levels are required")
  }
  unknown <- setdiff(unique(group), levels)
  if (length(unknown) > 0L) stop("Group values not among the declared levels: ", toString(unknown))
  g <- factor(group, levels = levels)
  counts <- table(g)
  if (any(counts < 2L)) {
    stop("Each group needs at least two experimental units: ", toString(names(counts)[counts < 2L]))
  }
  if (!identical(settings$posthoc, "dunn") || !identical(settings$p_adjustment, "holm")) {
    stop("Only Dunn's comparisons with Holm's adjustment are available")
  }
  if (length(unique(response)) == 1L) {
    stop("Every value is the same: the Kruskal-Wallis statistic is undefined")
  }

  n_total <- length(response)
  k <- nlevels(g)
  kt <- stats::kruskal.test(response, g)
  ranks <- rank(response) # mean ranks for ties
  ties <- as.numeric(table(response))
  tie_sum <- sum(ties^3 - ties)
  tie_correction <- 1 - tie_sum / (n_total^3 - n_total)
  n <- as.numeric(counts)
  mean_rank <- as.numeric(tapply(ranks, g, mean))

  # Dunn's z from the joint ranking, variance corrected for ties
  exact <- NULL
  if (count_assignments(n) <= EXACT_MAX_ASSIGNMENTS) {
    d <- 2 * ranks
    if (any(d != round(d))) stop("exact p-value: doubled ranks are not whole numbers")
    exact <- exact_kruskal_p(d, g)
  }

  variance <- n_total * (n_total + 1) / 12 - tie_sum / (12 * (n_total - 1))
  idx <- pair_index(k)
  a <- idx[, "col"]
  b <- idx[, "row"]
  difference <- mean_rank[b] - mean_rank[a]
  z <- difference / sqrt(variance * (1 / n[a] + 1 / n[b]))
  p_unadjusted <- 2 * stats::pnorm(-abs(z))
  p_adjusted <- stats::p.adjust(p_unadjusted, method = "holm")
  comparisons <- lapply(seq_along(a), function(i) {
    list(
      group_a = levels[a[i]], group_b = levels[b[i]], mean_rank_difference = difference[i],
      z = z[i], p_unadjusted = p_unadjusted[i], p_adjusted = p_adjusted[i]
    )
  })

  summaries <- lapply(seq_len(k), function(i) {
    values <- response[g == levels[i]]
    q <- stats::quantile(values, c(0.25, 0.5, 0.75), type = 7, names = FALSE)
    list(
      group = levels[i], n = length(values), median = q[2L], q1 = q[1L], q3 = q[3L],
      minimum = min(values), maximum = max(values), mean_rank = mean_rank[i]
    )
  })
  h <- number(kt$statistic)
  iqr <- vapply(summaries, function(s) s$q3 - s$q1, numeric(1))
  smallest <- min(n)
  diagnostics <- list(
    list(
      diagnostic_id = "tie_correction",
      label = "Tie correction factor 1 − Σ(t³ − t)/(N³ − N)",
      computed = TRUE, statistic_name = "C", statistic = tie_correction, df = list(),
      p_value = NULL,
      note = paste0(
        sum(ties[ties > 1]), " of ", n_total, " values share their value with another",
        " (1 means no ties); H is divided by this factor"
      )
    ),
    list(
      diagnostic_id = "smallest_group", label = "Smallest group size",
      computed = TRUE, statistic_name = "n", statistic = smallest, df = list(), p_value = NULL,
      note = if (smallest >= 5) {
        "Review information only"
      } else if (!is.null(exact)) {
        "Below 5: the exact p-value is reported; the chi-squared one is approximate"
      } else {
        paste0(
          "Below 5: the chi-squared approximation can be inaccurate, and these group sizes ",
          "allow too many assignments for the exact p-value"
        )
      }
    ),
    list(
      diagnostic_id = "group_iqr_ratio", label = "Largest / smallest group interquartile range",
      computed = min(iqr) > 0, statistic_name = "ratio",
      statistic = if (min(iqr) > 0) max(iqr) / min(iqr) else NULL, df = list(), p_value = NULL,
      note = if (min(iqr) > 0) {
        "Review information only: H reads as a shift in location only if the shapes are alike"
      } else {
        "Not computed: a group has an interquartile range of zero"
      }
    )
  )

  list(
    status = "completed",
    model = list(
      family = "kruskal_wallis",
      test = "stats::kruskal.test",
      exact_max_assignments = EXACT_MAX_ASSIGNMENTS,
      posthoc = "Dunn",
      p_adjustment = "holm",
      levels = as.list(levels),
      quantile_type = 7L
    ),
    sample_information = list(
      n_total = n_total, experimental_units = length(unique(unit)), group_count = k
    ),
    test = list(
      statistic_name = "H",
      statistic = h,
      df = as.integer(number(kt$parameter)),
      p_value = if (is.null(exact)) number(kt$p.value) else exact$p,
      p_method = if (is.null(exact)) "chi_squared_approximation" else "exact_permutation",
      tie_correction = tie_correction,
      tied_values = as.integer(sum(ties[ties > 1])),
      p_chi_squared = number(kt$p.value),
      p_exact = if (is.null(exact)) NULL else exact$p,
      exact_assignments = if (is.null(exact)) NULL else as.integer(exact$assignments)
    ),
    group_summaries = summaries,
    comparisons = comparisons,
    effect_sizes = list(
      list(
        name = "epsilon_squared", value = h / (n_total - 1),
        basis = "H / (N - 1); descriptive, no interval"
      )
    ),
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
  result$method_id <- "kruskal_wallis"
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
