# 후보와 원 단어층의 독립 대조 및 파일럿/전체 일치 검증.
suppressPackageStartupMessages(library(data.table))
root <- getwd()
r <- readRDS("outputs/seoul_search_20260914/results/search.rds")
c <- fread("outputs/seoul_search_20260914/results/candidates.csv",encoding="UTF-8")
w <- fread(r$source_paths[["words"]],encoding="UTF-8")
stopifnot(nrow(c)==sum(r$counts$candidates),!anyDuplicated(c$case_id))
within <- c[route=="within_word_spelling"]
idx <- match(within$word_id,w$word_id)
stopifnot(!anyNA(idx),all(within$token==w$orthography[idx]),all(abs(within$start-w$start[idx])<1e-9),
          all(abs(within$end-w$end[idx])<1e-9))
cross <- c[route=="between_words_same_utterance"]
i <- match(cross$word_id,w$word_id); j <- match(cross$word_id_right,w$word_id)
stopifnot(!anyNA(i),!anyNA(j),all(w$source_file[i]==w$source_file[j]),
          all(w$utt_id[i]==w$utt_id[j]),all(w$interval_index[j]==w$interval_index[i]+1L))
# 별도 코드로 원 단어층의 모든 ㄴㄹ/ㄹㄴ 위치를 다시 계산한다.
pure <- w[grepl("^[가-힣]+$",orthography)]
patterns <- lapply(unique(pure$orthography),function(s) {
  n <- utf8ToInt(s)-44032L
  if(length(n)<2L) return(integer())
  a <- head(n%%28L,-1L); b <- tail(n%/%588L,-1L)
  which((a==4L & b==5L)|(a==8L & b==2L))
})
names(patterns) <- unique(pure$orthography)
expected <- unlist(lapply(seq_len(nrow(pure)),function(i) {
  p <- patterns[[pure$orthography[i]]]
  if(length(p)) paste(pure$word_id[i],p,sep="|") else character()
}),use.names=FALSE)
actual <- c[phenomenon=="LLN" & route=="within_word_spelling",paste(word_id,position,sep="|")]
stopifnot(identical(sort(expected),sort(actual)))
pilot <- fread("outputs/seoul_search_20260914/pilot/candidates.csv",encoding="UTF-8")
stopifnot(setequal(pilot$case_id,c[source_file %in% pilot$source_file,case_id]))
stopifnot(all(c$human_realization=="unreviewed"),all(c$human_structure=="unreviewed"))
counts <- c[,.N,by=.(phenomenon,route)]
stopifnot(identical(counts$N,r$counts$candidates[match(paste(counts$phenomenon,counts$route),paste(r$counts$phenomenon,r$counts$route))]))
audit <- list(passed=TRUE,candidate_rows=nrow(c),unique_case_ids=TRUE,
   original_word_ids_and_times_verified=TRUE,word_adjacency_and_same_utterance_verified=TRUE,
   independent_lln_boundary_search_identical=TRUE,pilot_full_case_ids_identical=TRUE,
   human_judgments_unmodified=TRUE,
   candidate_sha256=digest::digest("outputs/seoul_search_20260914/results/candidates.csv",algo="sha256",file=TRUE))
jsonlite::write_json(audit,"outputs/seoul_search_20260914/SEARCH_VALIDATION.json",auto_unbox=TRUE,pretty=TRUE)
print(audit)
