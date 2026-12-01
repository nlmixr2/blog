## Figures for the CAC ordinal-model deck.  Same model, data and cached fits
## as the post (../index.Rmd), drawn larger for slides.  Run from presentation/:
##   Rscript make-figures.R
##
## The post's fits are cached with nlmixr2save's `:=`, which refits (and
## rewrites the zip) if the call differs.  To keep the post's cache safe, the
## post code runs in a temporary copy of the post folder.
library(rxode2)
library(nlmixr2)
library(dplyr)
library(tidyr)
library(ggplot2)
rxSetProgressBar(FALSE)

here <- getwd()
tmp <- file.path(tempdir(), "cac-post")
dir.create(tmp, showWarnings = FALSE)
file.copy(c("../index.Rmd", Sys.glob("../*.zip")), tmp, overwrite = TRUE)
setwd(tmp)
knitr::purl("index.Rmd", output = "post.R", documentation = 0, quiet = TRUE)
pdf(NULL)                     # the post's plots are drawn and discarded
source("post.R", echo = FALSE)
dev.off()
setwd(here)

theme_set(theme_bw(base_size = 17))
slide <- function(p, file, w = 11, h = 5.6) {
  ggsave(file.path("images", file), p, width = w, height = h, dpi = 120)
}
armCols <- c(Vehicle = "#5a6b80", "0.1%" = "#4f81bd", "0.2%" = "#e08836",
             "0.7%" = "#b40000")

## --- typical patient over 24 h --------------------------------------------
slide(ggplot(typ, aes(time, mean, color = arm)) +
        geom_hline(yintercept = baseMean, linetype = "dashed", color = "gray40") +
        annotate("text", x = 24, y = baseMean, label = "no drop (baseline)",
                 hjust = 1, vjust = -0.5, size = 5.5, color = "gray30") +
        geom_line(linewidth = 1.5) +
        scale_color_manual(values = armCols) +
        coord_cartesian(ylim = c(0, 3.1)) +
        labs(x = "time after the drop (h)", y = "expected itching score",
             color = NULL) +
        theme(legend.position = "bottom"),
      "fig-typical.png", w = 9, h = 5.4)

## --- probabilities at 24 h ------------------------------------------------
slide(typ |>
        filter(time == 24) |>
        select(arm, all_of(pcols), p_4) |>
        pivot_longer(-arm, names_to = "score", values_to = "p") |>
        mutate(score = factor(as.numeric(sub("p_", "", score)))) |>
        ggplot(aes(arm, p, fill = score)) +
        geom_col() +
        scale_fill_viridis_d(direction = -1) +
        labs(x = NULL, y = "probability", fill = "itching\nscore"),
      "fig-probs24.png", w = 8, h = 5.4)

## --- parameter correlations (identifiability) -----------------------------
pars <- c("a_0.5", "a_2.5", "a_3", "Vb", "Emax", "v_3", "d_2.5")
cm <- cov2cor(fitA$cov)[pars, pars]
cmDf <- as.data.frame(as.table(cm)) |>
  mutate(Var1 = factor(Var1, pars), Var2 = factor(Var2, rev(pars)))
slide(ggplot(cmDf, aes(Var1, Var2, fill = Freq)) +
        geom_tile(color = "white") +
        geom_text(aes(label = sprintf("%.2f", Freq),
                      color = abs(Freq) > 0.6), size = 5.5) +
        scale_color_manual(values = c("TRUE" = "white", "FALSE" = "#0f243e"), guide = "none") +
        scale_fill_gradient2(low = "#1f497d", mid = "white", high = "#b40000",
                             limits = c(-1, 1)) +
        labs(x = NULL, y = NULL, fill = "correlation") +
        theme(panel.grid = element_blank()),
      "fig-cor.png", w = 8.5, h = 6)

## --- observed vs predicted frequencies (paper Figure 2 style) -------------
slide(ggplot(obsFreq, aes(score, freq)) +
        geom_col(fill = "gray75", width = 0.4) +
        geom_line(data = pred, aes(color = type, linetype = type), linewidth = 0.9) +
        geom_point(data = pred, aes(color = type), size = 1.2) +
        facet_grid(arm ~ visit) +
        scale_x_continuous(breaks = 0:4) +
        scale_color_manual(values = c("With variability" = "#1f497d",
                                      "Typical patient" = "#b40000")) +
        labs(x = "itching score", y = "frequency", color = NULL, linetype = NULL) +
        theme_bw(base_size = 15) +
        theme(legend.position = "bottom"),
      "fig-obspred.png", w = 13.5, h = 6.6)

## --- observed vs fitted stacked bars ----------------------------------------
slide(ggplot(stack, aes(arm, freq, fill = score)) +
        geom_col() +
        facet_grid(source ~ visit) +
        scale_fill_viridis_d(direction = -1) +
        labs(x = NULL, y = "proportion", fill = "itching\nscore") +
        theme(axis.text.x = element_text(angle = 45, hjust = 1)),
      "fig-stacked.png", w = 11, h = 6.4)

## --- categorical VPC at 24 h ----------------------------------------------
p <- vpc::vpc_cat(
  obs = obs24, sim = sim24,
  obs_cols = list(id = "id", idv = "conc", dv = "dv"),
  sim_cols = list(id = "id", idv = "conc", dv = "dv", sim = "rep"),
  bins = c(-0.05, 0.05, 0.15, 0.45, 0.75),
  smooth = FALSE,
  xlab = "olopatadine concentration (%)", ylab = "proportion"
)
slide(p + theme_bw(base_size = 15), "fig-vpc.png", w = 13.5, h = 6.6)

## --- numbers quoted on the slides --------------------------------------------
cat("over:", over, "\n")
print(fitF$theta[cand])
cat("objf fitF", fitF$objf, "fitF2", fitF2$objf, "fitA", fitA$objf, "\n")
cat("cov fitF", fitF$covMethod, "fitF2", fitF2$covMethod, "fitA", fitA$covMethod, "\n")
free <- iniF$name[!is.na(iniF$ntheta) & !iniF$fix]
est <- data.frame(parameter = free, truth = truth[free],
                  FOCEi = fitF2$theta[free], AGQ = fitA$theta[free],
                  rseA = fitA$parFixedDf[free, "%RSE"])
write.csv(est, "images/estimates.csv", row.names = FALSE)
print(est)
cat("omega SD", sqrt(fitF2$omega[1, 1]), sqrt(fitA$omega[1, 1]), "\n")
cat("baseline typical mean", baseMean, "\n")
