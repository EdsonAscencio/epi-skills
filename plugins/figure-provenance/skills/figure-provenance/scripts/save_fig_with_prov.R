# save_fig_with_prov.R
# Bind every saved figure to the exact code + environment + reasoning that produced it.
# Reference implementation of the .prov.json sidecar. You can source() it, or write the
# ggsave() + jsonlite::write_json() block from SKILL.md out at each save site instead.

FIG_PROV_SCHEMA_VERSION <- "1.0.0"   # single source of truth for the sidecar contract

`%||%` <- function(a, b) if (is.null(a)) b else a

.fp_need <- function(pkg) {
  if (!requireNamespace(pkg, quietly = TRUE))
    stop(sprintf("figure-provenance requires '%s' (install.packages('%s'))", pkg, pkg), call. = FALSE)
}

.fp_git <- function(args) {
  out <- tryCatch(suppressWarnings(system2("git", args, stdout = TRUE, stderr = FALSE)),
                  error = function(e) character(0))
  if (length(out) == 0L || !nzchar(out[[1L]])) NA_character_ else trimws(out[[1L]])
}

.fp_git_dirty <- function() {
  out <- tryCatch(suppressWarnings(system2("git", c("status", "--porcelain"), stdout = TRUE, stderr = FALSE)),
                  error = function(e) NULL)
  if (is.null(out) || !is.null(attr(out, "status"))) NA else length(out) > 0L
}

.fp_hash <- function(path) {
  if (!file.exists(path)) return(list(algo = NA_character_, value = NA_character_))
  if (requireNamespace("digest", quietly = TRUE))
    return(list(algo = "sha256", value = digest::digest(file = path, algo = "sha256")))
  list(algo = "md5", value = unname(tools::md5sum(path)))   # base fallback if digest absent
}

.fp_renv_lock_hash <- function(start = getwd()) {
  dir <- normalizePath(start, mustWork = FALSE)
  repeat {
    lock <- file.path(dir, "renv.lock")
    if (file.exists(lock)) return(.fp_hash(lock)$value)
    parent <- dirname(dir)
    if (identical(parent, dir)) return(NA_character_)
    dir <- parent
  }
}

.fp_packages <- function(which = c("key", "all", "none")) {
  which <- match.arg(which)
  if (which == "none") return(NULL)
  si <- sessionInfo()
  pkgs <- c(si$otherPkgs, si$loadedOnly)
  if (length(pkgs) == 0L) return(NULL)
  versions <- setNames(lapply(pkgs, function(p) p$Version), vapply(pkgs, function(p) p$Package, ""))
  if (which == "all") return(versions)
  keep <- intersect(names(versions),
                    c("ggplot2", "dlnm", "mixmeta", "mgcv", "sf", "terra", "INLA",
                      "brms", "targets", "dplyr", "tidyr", "data.table"))
  versions[keep]
}

# Emit a provenance sidecar for any already-written artifact (figure, table, raster, ...).
fig_prov_record <- function(path,
                            recipe = NULL,
                            script = NULL,
                            targets_object = NULL,
                            inputs = NULL,
                            reasoning = NULL,
                            seed = NULL,
                            packages = c("key", "all", "none"),
                            extra = list()) {
  .fp_need("jsonlite")
  if (is.null(recipe))
    warning("fig_prov_record(): no 'recipe' — the plain-language 'how it was made' is the point of the sidecar.",
            call. = FALSE)

  h <- .fp_hash(path)
  input_records <- if (is.null(inputs)) NULL else lapply(inputs, function(p) {
    ih <- .fp_hash(p); list(path = p, hash_algo = ih$algo, hash = ih$value)
  })

  rec <- list(
    prov_schema_version = FIG_PROV_SCHEMA_VERSION,
    created_utc = format(Sys.time(), "%Y-%m-%dT%H:%M:%SZ", tz = "UTC"),
    figure = list(
      path = path,
      output_hash_algo = h$algo,
      output_hash = h$value,
      bytes = if (file.exists(path)) as.integer(file.info(path)$size) else NA_integer_
    ),
    code = list(
      script = script %||% NA_character_,
      targets_object = targets_object %||% NA_character_,
      git = list(
        commit = .fp_git(c("rev-parse", "HEAD")),
        branch = .fp_git(c("rev-parse", "--abbrev-ref", "HEAD")),
        dirty  = .fp_git_dirty(),
        remote = .fp_git(c("config", "--get", "remote.origin.url"))
      )
    ),
    environment = list(
      r_version = R.version.string,
      platform = R.version$platform,
      renv_lock_hash = .fp_renv_lock_hash(),
      rng = list(seed = seed %||% NA_integer_, kind = RNGkind()[[1L]]),
      packages = .fp_packages(packages)
    ),
    recipe = recipe %||% NA_character_,
    reasoning_pointer = reasoning %||% NA_character_,
    inputs = input_records
  )
  if (length(extra)) rec$extra <- extra

  sidecar <- paste0(path, ".prov.json")
  jsonlite::write_json(rec, sidecar, auto_unbox = TRUE, pretty = TRUE, null = "null", na = "null")
  invisible(rec)
}

# ggsave() + provenance sidecar in one call.
save_fig_with_prov <- function(path, plot = ggplot2::last_plot(), ...,
                               recipe = NULL, script = NULL, targets_object = NULL,
                               inputs = NULL, reasoning = NULL, seed = NULL,
                               packages = c("key", "all", "none")) {
  .fp_need("ggplot2")
  ggplot2::ggsave(filename = path, plot = plot, ...)
  fig_prov_record(path, recipe = recipe, script = script, targets_object = targets_object,
                  inputs = inputs, reasoning = reasoning, seed = seed, packages = packages)
  invisible(path)
}
