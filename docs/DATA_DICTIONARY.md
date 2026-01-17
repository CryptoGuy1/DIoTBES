# Data Dictionary

## Overview

This document defines all columns in the experimental dataset.

## Input Features (for ML modeling)

| Column | Type | Unit | Range | Description |
|--------|------|------|-------|-------------|
| `MaxMessageCount` | int | - | [10, 300] | Maximum transactions per block |
| `BatchTimeout` | float | seconds | [0.5, 5.0] | Block creation timeout |
| `Workers` | int | - | [1, 150] | Concurrent Caliper workers |
| `SensorCount` | int | - | [3, 500] | Number of IoT sensor endpoints |
| `EmissionRate` | float | Hz | [0.1, 10.0] | Transaction rate per sensor |

**Note:** `TxVolume` is metadata controlling experiment duration and should NOT be used as a modeling feature.

## Target Variables

| Column | Type | Unit | Description |
|--------|------|------|-------------|
| `TPS_Committed` | float | tx/s | Committed transaction throughput |
| `Latency_Avg_s` | float | seconds | Mean transaction latency |
| `J_tx_Incremental` | float | Joules | Energy per transaction (above baseline) |

## Transaction Metrics

| Column | Type | Unit | Description |
|--------|------|------|-------------|
| `TX_Submitted` | int | - | Total transactions submitted |
| `TX_Committed` | int | - | Successfully committed transactions |
| `TX_Failed` | int | - | Failed transactions |
| `Duration_s` | float | seconds | Experiment duration |
| `TPS_Submitted` | float | tx/s | Submission throughput |
| `Success_Rate` | float | % | TX_Committed / TX_Submitted × 100 |

## Latency Metrics

| Column | Type | Unit | Description |
|--------|------|------|-------------|
| `Latency_Avg_s` | float | seconds | Mean latency |
| `Latency_Min_s` | float | seconds | Minimum latency |
| `Latency_Max_s` | float | seconds | Maximum latency |
| `Latency_P50_ms` | float | ms | 50th percentile (median) |
| `Latency_P95_ms` | float | ms | 95th percentile |
| `Latency_P99_ms` | float | ms | 99th percentile |
| `Latency_P999_ms` | float | ms | 99.9th percentile |

## Power Metrics

| Column | Type | Unit | Description |
|--------|------|------|-------------|
| `Power_Total_W` | float | Watts | Total wall power |
| `Power_Baseline_W` | float | Watts | Idle system power |
| `Power_Incremental_W` | float | Watts | Workload-attributable power |

**Relationship:** `Power_Incremental_W = Power_Total_W - Power_Baseline_W`

## Energy Metrics

| Column | Type | Unit | Description |
|--------|------|------|-------------|
| `Energy_Total_Wh` | float | Wh | Total energy consumed |
| `Energy_Incremental_Wh` | float | Wh | Workload-attributable energy |
| `J_tx_Total` | float | J/tx | Total energy per transaction |
| `J_tx_Incremental` | float | J/tx | Incremental energy per transaction |

**Calculation:** `J_tx = Power_W / TPS_Committed`

## Carbon Metrics

| Column | Type | Unit | Description |
|--------|------|------|-------------|
| `EF_kgCO2_per_kWh` | float | kg/kWh | Emission factor |
| `CO2_tx_Total_g` | float | g/tx | Total CO₂ per transaction |
| `CO2_tx_Incremental_g` | float | g/tx | Incremental CO₂ per transaction |

**Emission Factor:** 0.47 kg CO₂/kWh (EPA eGRID 2023, RMPA subregion)

**Calculation:** `CO2_tx_g = (J_tx / 3600) × EF × 1000`

## Composite Metrics

| Column | Type | Unit | Description |
|--------|------|------|-------------|
| `EDP_Incremental_Js` | float | J·s | Energy-Delay Product |
| `SI_Incremental` | float | - | Sustainability Index |

**Calculations:**
- `EDP = J_tx × Latency_s`
- `SI = TPS / (Power × Latency)`

## Regime Classification

| Column | Type | Values | Description |
|--------|------|--------|-------------|
| `Regime` | str | Operational, Degraded | System operating regime |

**Classification Criteria:**
- **Operational:** Success_Rate ≥ 95% AND Latency_P99_ms ≤ 800
- **Degraded:** Otherwise

## Metadata

| Column | Type | Description |
|--------|------|-------------|
| `Config_ID` | str | Configuration identifier |
| `Set` | str | Training, Anchor, or Validation |
| `Trial` | int | Trial number (1-5) |
| `Timestamp` | datetime | Experiment timestamp |
| `TxVolume` | int | Total transactions (metadata only) |
