# Announcement: nlmixr2bayes

Post: https://blog.nlmixr2.org/blog/2026-12-22-nlmixr2bayes/
Video: https://youtu.be/GnUFBBxRVA8
Previous post (priors): https://blog.nlmixr2.org/blog/2026-12-14-priors/
Previous video (priors): https://youtu.be/xdn_SQHSrZc

---

## Email

**Subject:** nlmixr2bayes is on CRAN: Bayesian estimation with the nlmixr2 model you already have

Hi all,

"Can nlmixr2 do Bayesian estimation?" is one of the questions I get most.
Until now the answer was to write your model again in Stan, and then
maintain both versions.

`nlmixr2bayes`, on CRAN as of today, takes a different route. It links Stan
to the likelihood nlmixr2 already uses, so your model stays as it is. You
add priors and change the estimation method:

```r
install.packages("nlmixr2bayes")

fit <- nlmixr2(one.cmt, theo_sd, est = "nuts")
```

There are two blog posts to go with it.

**1. Priors in nlmixr2**

The previous post covers how to write a prior next to its parameter in
`ini({})`, such as `prior(tka) ~ dnorm(0.47, 0.2)`. FOCEi and several
other methods then use it to find the single most likely set of
estimates. In its example, a study that misses absorption borrows what
an earlier, richer study learned.

- Post: https://blog.nlmixr2.org/blog/2026-12-14-priors/
- Video: https://youtu.be/xdn_SQHSrZc

**2. nlmixr2bayes: Stan, without rewriting your model**

Today's post takes the same kind of `prior()` lines and samples the whole
posterior:

- **You get an ordinary nlmixr2 fit back.** Parameter tables, IPRED, CWRES
  and plots work as usual, and the full `stanfit` object is there for
  `bayesplot`, `loo` and the rest of the Stan tools.
- **Your dosing and model features come along.** Infusions, lag times,
  steady state, censoring and delay differential equations all work,
  because Stan never has to solve the model itself.
- **It's fast.** In the post's benchmark, it gave 2.4 times as many
  effective samples per second as a hand-written Stan version of the same
  model, and the posterior means agreed to within 0.01.
- **It's checked.** The post lists the tests, including comparisons with
  finite differences, quadrature and a native Stan model.

If you already added priors after the first post, **check the ones on
between-subject variability before you switch**. `invWishart(20)` is
usually centered on your omega in a FOCEi fit. Stan reads that omega as a
scale matrix instead, so the same line is a different prior.

- Post: https://blog.nlmixr2.org/blog/2026-12-22-nlmixr2bayes/
- Video: https://youtu.be/GnUFBBxRVA8

Thank you to Lukas Widmer, who wrote the prototype Stan integration this
grew from. This is a first release, so bug reports and feature requests
are very welcome at https://github.com/nlmixr2/nlmixr2bayes/issues.

Best,
Matt

---

## LinkedIn

You can now run your nlmixr2 model in Stan without rewriting it.

nlmixr2bayes is on CRAN as of today. Instead of translating your model into
Stan's language, it links Stan to the likelihood nlmixr2 already uses:

✍️ Add prior() lines to your model, change the method to est = "nuts", and
sample the full posterior
📦 Get an ordinary nlmixr2 fit back, with the whole stanfit object inside
💉 Keep your infusions, lag times, censoring and delay differential
equations
⚡ 2.4x the effective samples per second of a hand-written Stan version of
the same model in our benchmark

Thank you to Lukas Widmer, who wrote the prototype Stan integration.

install.packages("nlmixr2bayes")

Post: https://blog.nlmixr2.org/blog/2026-12-22-nlmixr2bayes/
Narrated video: https://youtu.be/GnUFBBxRVA8

#pharmacometrics #nlmixr2 #rstats #stan #bayesian
