#!/bin/bash
# Monthly GitHub search counts for the nlmixr2 organization.
# Run from this folder: ./github-metrics.sh  (needs an authenticated `gh`; ~10 min due to search rate limits)
# Commit counts are default-branch commits only. Months after today are skipped.
# monthly counts for org:nlmixr2
out=github-metrics.tsv
echo -e "month\tprs\tissues\tcommits\tcommits_noblog\tai_pr_body\tai_commit_coauthor" > $out
for y in 2024 2025 2026 2027; do for m in 01 02 03 04 05 06 07 08 09 10 11 12; do
  s="$y-$m-01"; e=$(date -d "$s +1 month -1 day" +%F)
  [[ "$s" > "$(date +%F)" ]] && break
  q(){ gh api -X GET "search/$1" -f q="$2" -f per_page=1 --jq .total_count 2>/dev/null; sleep 2.3; }
  pr=$(q issues "org:nlmixr2 is:pr created:$s..$e")
  is=$(q issues "org:nlmixr2 is:issue created:$s..$e")
  co=$(q commits "org:nlmixr2 committer-date:$s..$e")
  cn=$(q commits "org:nlmixr2 -repo:nlmixr2/blog committer-date:$s..$e")
  ap=$(q issues "org:nlmixr2 is:pr created:$s..$e \"Claude Code\" in:body")
  ac=$(q commits "org:nlmixr2 committer-date:$s..$e \"Co-Authored-By: Claude\"")
  echo -e "$y-$m\t$pr\t$is\t$co\t$cn\t$ap\t$ac" | tee -a $out
done; done
