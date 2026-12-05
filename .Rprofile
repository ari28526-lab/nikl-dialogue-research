local({
  # Keep user-installed R packages outside the research repository and Dropbox.
  r_user_library <- file.path(Sys.getenv("LOCALAPPDATA"), "R", "win-library", paste(R.version$major, R.version$minor, sep = "."))
  dir.create(r_user_library, recursive = TRUE, showWarnings = FALSE)
  .libPaths(unique(c(r_user_library, .libPaths())))
  options(repos = c(CRAN = "https://cloud.r-project.org"))
})
