## Figures for the priors deck.  Same models, data and fits as the post
## (../index.Rmd), drawn larger for slides.  Run from presentation/:
##   Rscript make-figures.R
##
## The post's fits take seconds, so the post code is simply rerun (in a
## temporary folder, so nothing is written next to the post).
library(rxode2)
library(nlmixr2)
library(dplyr)
library(tidyr)
library(ggplot2)
rxSetProgressBar(FALSE)

here <- getwd()
tmp <- file.path(tempdir(), "priors-post")
dir.create(tmp, showWarnings = FALSE)
file.copy("../index.Rmd", tmp, overwrite = TRUE)
setwd(tmp)
knitr::purl("index.Rmd", output = "post.R", documentation = 0, quiet = TRUE)
pdf(NULL)
source("post.R", echo = FALSE)
dev.off()
setwd(here)

theme_set(theme_bw(base_size = 17))
slide <- function(p, file, w = 11, h = 5.6) {
  ggsave(file.path("images", file), p, width = w, height = h, dpi = 120)
}
navy <- "#1f497d"; red <- "#b40000"; gray <- "#5a6b80"; orange <- "#e08836"

## --- the data: what the sparse study keeps --------------------------------
obs <- theo_sd |>
  filter(EVID == 0) |>
  mutate(kept = ifelse(TIME >= 3, "kept (3 h and later)", "dropped"))
slide(ggplot(obs, aes(TIME, DV, group = ID)) +
        annotate("rect", xmin = -Inf, xmax = 3, ymin = -Inf, ymax = Inf,
                 fill = "#f6d6a6", alpha = 0.45) +
        annotate("text", x = 1.5, y = 13.2, label = "absorption\nnot sampled",
                 size = 5.5, color = "gray25", lineheight = 0.9) +
        coord_cartesian(ylim = c(0, 13.8)) +
        geom_line(color = "gray80") +
        geom_point(aes(color = kept), size = 2.4) +
        scale_color_manual(values = c("dropped" = "gray70",
                                      "kept (3 h and later)" = navy)) +
        labs(x = "Time after dose (h)", y = "Theophylline (mg/L)", color = NULL) +
        theme(legend.position = "top"),
      "fig-data.png")

## --- three fits: tka and the ka variability --------------------------------
.est <- function(fit, what) {
  se <- sqrt(fit$cov["tka", "tka"])
  data.frame(fit = what,
             tka = fit$theta[["tka"]], lo = fit$theta[["tka"]] - 1.96 * se,
             hi = fit$theta[["tka"]] + 1.96 * se,
             omka = fit$omega["eta.ka", "eta.ka"])
}
three <- rbind(.est(fitFull, "Full data"),
               .est(fitSparse, "Sparse, no prior"),
               .est(fitPrior, "Sparse + prior")) |>
  mutate(fit = factor(fit, levels = rev(c("Full data", "Sparse, no prior",
                                          "Sparse + prior"))))
fitCols <- c("Full data" = gray, "Sparse, no prior" = orange,
             "Sparse + prior" = navy)
p1 <- ggplot(three, aes(tka, fit, color = fit)) +
  geom_vline(xintercept = 0.47, linetype = "dashed", color = "gray50") +
  geom_errorbar(aes(xmin = lo, xmax = hi), width = 0.2, linewidth = 1.2, orientation = "y") +
  geom_point(size = 4) +
  scale_color_manual(values = fitCols, guide = "none") +
  labs(x = "tka (log ka), 95% CI", y = NULL, title = "Typical absorption")
p2 <- ggplot(three, aes(omka, fit, fill = fit)) +
  geom_col(width = 0.55) +
  geom_text(aes(label = sprintf("%.3f", omka)), hjust = -0.15, size = 5.5) +
  scale_fill_manual(values = fitCols, guide = "none") +
  scale_x_continuous(limits = c(0, 0.52)) +
  labs(x = "omega of eta.ka", y = NULL, title = "Absorption variability") +
  theme(axis.text.y = element_blank())
ggsave("images/fig-three.png",
       gridExtra::arrangeGrob(p1, p2, ncol = 2, widths = c(1.35, 1)),
       width = 11, height = 4.6, dpi = 120)

## --- the same prior model under six methods --------------------------------
meth <- do.call(rbind, lapply(names(fits), function(n) {
  f <- fits[[n]]
  data.frame(est = n, tka = f$theta[["tka"]], tcl = f$theta[["tcl"]],
             tv = f$theta[["tv"]], `omega ka` = f$omega["eta.ka", "eta.ka"],
             check.names = FALSE)
})) |>
  pivot_longer(-est) |>
  mutate(est = factor(est, levels = rev(names(fits))),
         name = factor(name, levels = c("tcl", "tv", "tka", "omega ka")))
## same width of axis (0.4) in every panel, so small differences look small
span <- data.frame(name = factor(rep(c("tcl", "tv", "tka", "omega ka"), each = 2),
                                 levels = levels(meth$name)),
                   value = c(0.77, 1.17, 3.30, 3.70, 0.37, 0.77, 0.15, 0.55),
                   est = names(fits)[1])
slide(ggplot(meth, aes(value, est)) +
        geom_blank(data = span) +
        geom_point(size = 4, color = navy) +
        facet_wrap(~name, nrow = 1, scales = "free_x") +
        labs(x = "Estimate", y = NULL),
      "fig-methods.png", h = 4.8)

## --- one invWishart(20) line, two parameterizations ------------------------
grid <- seq(0.004, 1.2, length.out = 600)
iw <- do.call(rbind, lapply(c("nwpri", "general"), function(m) {
  ld <- vapply(grid, function(w) {
    om <- fitPrior$omega
    om["eta.ka", "eta.ka"] <- w
    rxPriorLogDensity(withPrior, theta = fitPrior$theta, omega = om,
                      method = m)$value
  }, numeric(1))
  d <- exp(ld - max(ld))
  data.frame(method = m, omega = grid, density = d / sum(d * diff(grid)[1]))
})) |>
  mutate(method = factor(method, levels = c("nwpri", "general"),
                         labels = c("NONMEM form (nwpri): centered on 0.4",
                                    "Scale-matrix form (general): mode 0.4/22")))
slide(ggplot(iw, aes(omega, density, color = method)) +
        geom_vline(xintercept = 0.4, linetype = "dashed", color = "gray50") +
        geom_line(linewidth = 1.6) +
        facet_wrap(~method, ncol = 1, scales = "free_y") +
        theme(strip.text = element_text(size = 16)) +
        scale_color_manual(values = c(navy, red)) +
        coord_cartesian(xlim = c(0, 1.2)) +
        labs(x = "omega of eta.ka (dashed: the 0.4 in ini())",
             y = "Prior density", color = NULL) +
        theme(legend.position = "none",
              axis.text.y = element_blank(), axis.ticks.y = element_blank()),
      "fig-iw.png")

## --- standard errors: sandwich vs Hessian on the prior fit -----------------
fitPriorRS <- nlmixr2(withPrior, sparse, "focei",
                      control = foceiControl(print = 0, covMethod = "r,s"))
se <- data.frame(
  parameter = c("tka", "tcl", "tv", "add.sd"),
  rs = sqrt(diag(fitPriorRS$cov))[c("tka", "tcl", "tv", "add.sd")],
  r  = sqrt(diag(fitPrior$cov))[c("tka", "tcl", "tv", "add.sd")])
write.csv(se, "images/se.csv", row.names = FALSE)
ofv <- data.frame(fit = c("Sparse, no prior", "Sparse + NWPRI prior",
                          "Sparse + general prior"),
                  objf = c(fitSparse$objf, fitPrior$objf, fitCauchy$objf))
write.csv(ofv, "images/ofv.csv", row.names = FALSE)
print(se); print(ofv)
