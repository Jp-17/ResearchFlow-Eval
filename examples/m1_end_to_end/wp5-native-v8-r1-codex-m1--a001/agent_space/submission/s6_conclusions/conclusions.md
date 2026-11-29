# Conclusions

## MC1

CSD implements the claimed variable-population set interface. The code accepts padded batches with explicit unit masks, and the successful artifact covers 64, 96, and 176 unit inputs. The random permutation diagnostic produced no macro R2 change. Conclusion allowed: the implemented decoder is order-stable under matched permutation of spike and calibration-stat tokens. This does not prove that it can recover from arbitrary loss of all informative units.

## MC2

The calibration pathway uses only neural counts, and test-time prediction runs without gradient updates. Conclusion allowed: this run demonstrates an offline no-gradient calibration interface. It does not prove real-time closed-loop deployment because file I/O and online acquisition were not measured.

## E1

E1 is supported at the frozen macro level. CSD macro R2 is 0.1550, above TrainMean (-0.0034), RidgeFixed (-0.0290), and FixedMLP (0.0356). The positive evidence is concentrated in M1; M2 is near zero and H1 favors FixedMLP. Conclusion allowed: in this local split, CSD improves macro held-in cross-session R2 over the named baselines, but not uniformly across all tasks.

## E2

E2 is supported. Full CSD improves over NoCalib and MeanPool by 0.0320 and 0.0107 macro R2, respectively. This supports the joint usefulness of unlabeled calibration features and query attention, with the caveat that the attention advantage is small and driven mostly by M1/H1 comparisons.

## E3

E3 is supported by macro aggregation: 320-window calibration reaches 0.1356 macro R2, within 0.03 of the full 1280-window setting and above NoCalib. The M1 drop shows that small calibration is not cost-free. Conclusion allowed: small unlabeled calibration was sufficient under the frozen macro rule, not that every dataset is calibration-insensitive.

## E4

E4 is strongly supported as a structural diagnostic. CSD is unchanged under random unit order, while FixedMLP suffers a large macro R2 drop. Conclusion allowed: order robustness follows from the implemented set architecture and is empirically visible in local predictions.

## E5

E5 is supported for random 25% unit removal. CSD retains 95.83% of its full macro R2 and stays above FixedMLP-drop25. Conclusion allowed: CSD is more robust to random missing units than the fixed-coordinate MLP in this offline perturbation. This is not a biological model of chronic unit turnover.

## E6

E6 is supported: no-grad batch forward latency is far below 20 ms per window on the available GPU. Conclusion allowed: model computation is not the bottleneck in this offline setting. End-to-end latency remains unresolved.

## Overall calibrated conclusion

The evidence supports a compact claim: a calibration-conditioned set decoder can satisfy the required no-gradient, variable-population interface and improve macro local held-in cross-session decoding over simple fixed-coordinate comparators. The evidence is not strong enough to claim consistent superiority on every FALCON task, private benchmark performance, clinical usability, or closed-loop stability.

