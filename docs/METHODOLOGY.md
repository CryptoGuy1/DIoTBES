# Methodology

## Experimental Setup

### Hardware Configuration

| Component | Specification |
|-----------|---------------|
| Operating System | Ubuntu 22.04 LTS |
| CPU | 8-core processor |
| RAM | 16 GB |
| Storage | SSD |

### Software Stack

| Component | Version |
|-----------|---------|
| Hyperledger Fabric | 2.5 |
| Hyperledger Caliper | 0.5.0 |
| Docker | 24.x |
| Node.js | 18.x |

### Energy Measurement

- **Device:** HOBO UX120-018 power logger
- **Sampling:** 1-second intervals
- **Measurement:** AC power at wall outlet
- **Baseline:** Measured with system idle, no workload

## Experimental Design

### Latin Hypercube Sampling

We use Latin Hypercube Sampling (LHS) to efficiently explore the configuration space with 90 training configurations. LHS ensures:
- Each parameter dimension is evenly sampled
- Better coverage than random sampling
- Reduced number of experiments needed

### Anchor Configurations

10 anchor configurations provide:
- Center point (repeated 3×) for variance estimation
- Corner points for boundary behavior
- Reproducibility verification

### Validation Set

15 held-out configurations using a different random seed ensure:
- Independent test data
- Unbiased model evaluation
- Generalization assessment

### Trials per Configuration

5 trials per configuration capture:
- Run-to-run variability
- Noise characteristics
- Confidence intervals

## Regime Classification

### Definition

System behavior is classified into two regimes:

**Operational:** Normal operation within acceptable bounds
- Success Rate ≥ 95%
- P99 Latency ≤ 800ms

**Degraded:** System under stress or experiencing failures
- Does not meet Operational criteria

### Rationale

- Models trained on Operational data predict normal behavior
- Degraded data identifies system boundaries
- Separate analysis prevents mixing incompatible behaviors

## Energy Attribution

### Total vs. Incremental

**Total Energy:** Wall power including baseline
- What the power meter measures
- Includes idle consumption

**Incremental Energy:** Workload-attributable consumption
- `P_incremental = P_total - P_baseline`
- Represents actual workload cost
- Used for optimization

### Carbon Accounting

Emission factor from EPA eGRID 2023, RMPA subregion:
- Value: 0.47 kg CO₂/kWh
- Source: 1036.6 lb CO₂/MWh converted
- Region: Rocky Mountain Power Area (Wyoming)

## Model Training

### Features

5 configuration parameters used as input features:
1. MaxMessageCount
2. BatchTimeout
3. Workers
4. SensorCount
5. EmissionRate

**Note:** TxVolume is excluded as it controls experiment duration, not system behavior.

### Targets

Primary prediction targets:
1. TPS_Committed (throughput)
2. Latency_Avg_s (latency)
3. J_tx_Incremental (energy)

### Algorithms

Evaluated algorithms:
- Linear Regression (baseline)
- Polynomial Regression (degree 2)
- Gradient Boosting (primary)
- Random Forest

### Cross-Validation

- 5-fold cross-validation on training set
- Held-out validation set for final evaluation
- Metrics: R², RMSE, MAPE
