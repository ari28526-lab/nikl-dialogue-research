# Small independent query parity check for the common representation pilot.
args <- commandArgs(trailingOnly=TRUE)
stopifnot(length(args) == 3)
.libPaths(c(args[[3]], .libPaths()))
pilot <- jsonlite::fromJSON(file.path(args[[1]], "RESULT.json"), simplifyVector=FALSE)
output <- list()
for (corpus in c("seoul", "modu")) {
  total <- 0; selected <- character(); counts <- integer(); machine <- 0; human <- 0
  for (source in pilot$sources) {
    if (source$entry$corpus != corpus) next
    path <- file.path(args[[1]], source$relative, "occurrences.parquet")
    x <- as.data.frame(arrow::read_parquet(path,
      col_select=c("occurrence_id", "pos_compare", "machine_group", "human_verified")))
    total <- total + nrow(x)
    machine <- machine + sum(!is.na(x$machine_group))
    human <- human + sum(x$human_verified)
    tab <- table(x$pos_compare)
    for (tag in names(tab)) {
      if (!(tag %in% names(counts))) counts[[tag]] <- 0
      counts[[tag]] <- counts[[tag]] + as.numeric(tab[[tag]])
    }
    if (length(selected) < 20)
      selected <- c(selected, head(x$occurrence_id[x$pos_compare == "NNG"], 20-length(selected)))
  }
  output[[corpus]] <- list(rows=total, machine_selected=machine, human_verified=human,
    pos_counts=as.list(counts[order(names(counts))]), selected_nng_ids=unname(selected))
}
jsonlite::write_json(output, args[[2]], pretty=TRUE, auto_unbox=TRUE)
