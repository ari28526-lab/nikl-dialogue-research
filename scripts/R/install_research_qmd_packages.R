# Install the reusable R/Quarto research baseline into the per-user R library.
# Large optional modeling stacks (brms/CmdStan, language models, external data
# downloads) are intentionally not installed here.

options(repos = c(CRAN = "https://cloud.r-project.org"), timeout = 1800, pkgType = "binary")

r_user_library <- file.path(Sys.getenv("LOCALAPPDATA"), "R", "win-library", paste(R.version$major, R.version$minor, sep = "."))
dir.create(r_user_library, recursive = TRUE, showWarnings = FALSE)
.libPaths(unique(c(r_user_library, .libPaths())))

package_groups <- list(
  qmd = c("knitr", "rmarkdown", "quarto", "yaml", "htmltools", "jsonlite", "renv", "languageserver", "reticulate", "tinytex"),
  data = c("tidyverse", "data.table", "janitor", "here", "fs", "readxl", "writexl"),
  corpus = c("quanteda", "quanteda.textstats", "quanteda.textplots", "quanteda.textmodels", "readtext", "tidytext", "tokenizers", "tm", "topicmodels", "text2vec"),
  phonetics = c("rPraat", "tuneR", "seewave", "wrassp", "phonTools", "emuR", "phonR"),
  statistics = c("lme4", "lmerTest", "emmeans", "ordinal", "performance", "parameters", "effectsize")
)

requested <- unique(unlist(package_groups, use.names = FALSE))
installed_before <- rownames(installed.packages(lib.loc = .libPaths()))
missing <- setdiff(requested, installed_before)
if (length(missing)) {
  install.packages(missing, lib = r_user_library, dependencies = c("Depends", "Imports", "LinkingTo"), Ncpus = 2)
}

versions <- vapply(requested, function(pkg) {
  if (requireNamespace(pkg, quietly = TRUE)) as.character(packageVersion(pkg)) else NA_character_
}, character(1))
groups <- vapply(requested, function(pkg) names(Filter(function(x) pkg %in% x, package_groups))[1], character(1))
manifest <- data.frame(group = groups, package = requested, version = unname(versions), stringsAsFactors = FALSE)

output_dir <- file.path("outputs", "environment")
dir.create(output_dir, recursive = TRUE, showWarnings = FALSE)
write.csv(manifest, file.path(output_dir, "r_qmd_package_manifest_20260914.csv"), row.names = FALSE, fileEncoding = "UTF-8")

if (anyNA(versions)) {
  print(manifest[is.na(manifest$version), ], row.names = FALSE)
  stop("Some requested research packages are still unavailable; see the manifest.", call. = FALSE)
}
print(manifest, row.names = FALSE)
cat("\nR/Quarto research baseline is ready in:\n", r_user_library, "\n", sep = "")
