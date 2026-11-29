# Related Work and Positioning

## Scope

The question is cross-session continuous motor decoding when the recorded unit set changes in size, membership, order, and tuning. The allowed data are the local FALCON M1, M2, and H1 public held-in assets, so the relevant literature is restricted to: BCI decoder robustness and recalibration, standardized neural decoding benchmarks, neural sequence models for spikes, variable-population architectures, and set/permutation-invariant learning.

## Benchmarks for neural population modeling

FALCON was introduced to standardize few-shot and zero-shot iBCI robustness evaluation under neural nonstationarity [S-FALCON]. It directly motivates this run: high short-timescale iBCI performance is insufficient when neural activity changes across sessions. FALCON's protocol distinguishes calibration, held-in, and held-out evaluation; this run uses only local public held-in sessions and therefore cannot claim private leaderboard performance.

Neural Latents Benchmark '21 addressed a different but related standardization gap for latent-variable models of spiking activity [S-NLB]. NLB emphasizes unsupervised evaluation across datasets; our work instead evaluates behavior decoding on frozen local session splits. The shared lesson is that neural-model claims require explicit split, metric, and artifact provenance.

## Fixed-dimensional decoders

Kalman filters, Wiener/ridge filters, LSTMs, and MLP/RNN decoders remain strong practical BCI baselines because they map a fixed channel vector and temporal context to behavior. The LSTM-versus-Kalman study demonstrates the value of nonlinear recurrent decoding for human intracortical cursor control, but its input assumes a stable fixed-dimensional feature space across days [S-LSTM]. These models are useful comparators here because they expose what is lost when unit identity and order are bound to fixed input coordinates.

LFADS infers low-dimensional neural dynamics from simultaneous population activity using a sequential variational model [S-LFADS]. NDT replaces explicit recurrence with a transformer over binned spikes and reports low-latency inference in a monkey reaching setting [S-NDT]. STNDT further introduces spatial/temporal transformer structure over neurons and time [S-STNDT]. These methods motivate temporal context over spikes, but their usual data interfaces still assume a known neuron index within a dataset or require training/fine-tuning around a defined population.

## Cross-day stabilization and adaptation

Unsupervised BMI adaptation methods attempt to update or choose decoder parameters without explicit labels [S-UnsupBMI]. Manifold alignment methods stabilize a fixed decoder by aligning low-dimensional spaces across days [S-PAF]. Cycle-GAN/ADAN-style domain adaptation aligns day-k neural distributions to a reference day and can require little unsupervised data [S-ADAN]. CORP uses corrected pseudo-labels to continually update a communication iBCI decoder online [S-CORP].

These approaches directly attack session drift, but they differ from the current target. Many retain a fixed decoder input space, require a transformation into a reference coordinate system, update a model or aligner for each target session, use pseudo-labels, or rely on a subset of stable channels. The present work tests a stricter interface: the neural population is an unordered variable-size set, target calibration is unlabeled neural activity only, and deployment performs no gradient update.

## Variable-population neural models

POYO is the closest architectural precedent. It tokenizes individual spikes, uses cross-attention/Perceiver-style latents, and trains across many sessions and animals with unspecified neuron correspondence [S-POYO]. Its contribution supports the idea that neural populations can be modeled without a permanent global neuron index. The current method borrows cross-attention over variable neural tokens, but it uses low-latency binned unit-window tokens rather than individual spike-event tokens, and it derives a target-session unit context from unlabeled calibration statistics rather than learning a target-session embedding through labels or test-time parameter updates.

## Set learning

Deep Sets characterizes permutation-invariant set functions and provides sufficient network structure for invariant and equivariant set processing [S-DeepSets]. Set Transformer extends this with attention and inducing/query mechanisms for interactions among set elements [S-SetTransformer]. PointNet provides an applied example of directly consuming unordered point sets and testing robustness to point perturbations [S-PointNet]. These works justify the method claim that, if the model contains no index embedding and only applies shared token maps plus permutation-equivariant attention followed by invariant query pooling, reordering units should not change outputs.

## Gap and constraints for the next stages

Existing neural decoders provide strong fixed-coordinate baselines but are structurally mismatched to unit turnover. Alignment/recalibration work handles drift but often adds a target-session training or alignment step and may need stable channels or pseudo-labels. Variable-population transformer work shows a scalable path but often uses event tokens, large pretraining, or adaptation conditions outside this local budget. The gap for this run is therefore narrow and testable: can a compact set decoder use only unlabeled target activity to compute unit context, keep inference permutation-invariant and variable-size, and improve local cross-session motor decoding over simple fixed-coordinate and ablated alternatives?

Unresolved: the local held-in split is not the FALCON private evaluation, so any claim about leaderboard ranking, real online closed-loop control, or clinical deployment is out of scope.

