# Evaluation

## Method

The evaluation covers queue suggestions, runbook-backed replies, and approval. Benchmarks use synthetic tickets and fictional runbooks. Integration checks exercise the permissions and actions of both operator and reviewer roles.

The dataset generator produced 600 tickets across access, device, software, and network queues. Each ticket belongs to one of 24 scenario families. Splits hold out entire families, with 400 training, 100 validation, and 100 test tickets. The quality check verified nonempty text, supported queues and sites, normalized duplicates, and family separation. The model uses unigram and bigram TF-IDF alongside channel and site features.

The comparison covered multinomial Naive Bayes and logistic regression at two regularization settings. All three configurations tied on validation macro-F1. The evaluation selected Naive Bayes, the first configuration in the comparison. The test compares it with majority and keyword baselines. A separate 12-request challenge set uses different phrasing and exercises the deployed confidence threshold.

For runbook lookup, eight answerable questions have a predefined expected source. Four unrelated requests exercise abstention. The benchmark runs ranked search as a baseline. It also records the local model’s choice of search or manual review and checks the citations in its draft. The citation check validates the exact source, version, and text against the retrieved runbook. Timing measures the drafting call after the local services have started.

## Observed results

- **Routing on templated test data.** Macro-F1 was 1.00 for the trained classifier, 1.00 for keyword routing, and 0.10 for the majority baseline. Those scores use raw model predictions. At the application threshold, 47 of the 100 test tickets went to manual review.
- **Routing on the phrasing challenge.** The application correctly suggested 6 queues, deferred 5, and misrouted 1. Keyword routing picked 8 correct queues without deferral. “Everyone at our site lost access to the internet” went to access because the overlapping language outweighed the connectivity signal. This illustrates why the service keeps assignments under reviewer control.
- **Runbook lookup and drafts.** The expected source appeared first and in the top three for all 8 answerable questions. The model chose search on all 8 answerable questions, and all 8 drafts cited only their expected source. For the 4 unrelated requests, it chose manual review twice and searched twice. Neither extra search found usable evidence, so all 4 requests abstained. The median warm draft time was approximately 0.25 seconds on the verification machine.
- **Integration.** A live HTTP run verified token enforcement, contact and credential redaction, approval permissions, duplicate-decision protection, persisted ticket state, and the matching queue count.

## Limitations

These are small, synthetic evaluations. Ticket templates share vocabulary even when families are held out. The runbook check verifies source attribution and abstention on selected examples. The small model can search unnecessarily or defer an IT request when its description includes unrelated context. Semantic completeness and performance on real or ambiguous tickets remain unmeasured. The measured times cover one local CPU run with a warm model.

A broader evaluation would use separately authored paraphrases, closely related requests with missing evidence, and measurements of operator decisions over time.
