args <- commandArgs(trailingOnly = TRUE)
stopifnot(length(args) == 1L)
root <- args[[1L]]
manifest <- jsonlite::fromJSON(file.path(root, 'RESULT.json'), simplifyVector = FALSE)
totals <- list()
for (source in manifest$sources) {
  path <- file.path(root, source$relative, 'frequencies.csv.gz')
  con <- gzfile(path, open = 'rt', encoding = 'UTF-8')
  raw <- tryCatch(read.csv(con, colClasses = 'character', check.names = FALSE,
                          na.strings = NULL), finally = close(con))
  names(raw) <- sub('^\ufeff', '', names(raw))
  data <- as.data.frame(lapply(raw, function(column) {
    unlist(lapply(column, jsonlite::fromJSON), use.names = FALSE)
  }), stringsAsFactors = FALSE)
  for (unit in c('morpheme', 'word', 'eojeol')) {
    a <- data[data$unit == unit & data$mode == 'collapsed', ]
    b <- data[data$unit == unit & data$mode == 'split', ]
    left <- tapply(as.numeric(a$frequency), a$base_key, sum)
    right <- tapply(as.numeric(b$frequency), b$base_key, sum)
    stopifnot(identical(left, right))
    stopifnot(sum(left) == source$counts[[paste0(unit, ':events')]])
  }
  corpus <- source$corpus
  if (is.null(totals[[corpus]])) totals[[corpus]] <- 0
  totals[[corpus]] <- totals[[corpus]] + sum(as.numeric(
    data$frequency[data$unit == 'morpheme' & data$mode == 'collapsed']))
}
cat(jsonlite::toJSON(list(status = 'passed_R_csv_accounting', sources = length(manifest$sources),
                         morphemes = totals), auto_unbox = TRUE), '\n')
