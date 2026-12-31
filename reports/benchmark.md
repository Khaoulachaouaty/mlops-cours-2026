# Benchmark de latence — german-credit, modèle v11

1000 appels par backend, après 10 appels de chauffe · x86_64 · Python 3.12.15

| Backend | P50 (ms) | P95 (ms) | P99 (ms) |
|---|---|---|---|
| sklearn_pipeline | 35.603 | 58.810 | 86.128 |
| onnx_python | 0.551 | 4.042 | 7.453 |
| onnx_batch_100 | 2.734 | 8.602 | 12.493 |

Accélération ONNX vs scikit-learn (P50, 1 ligne) : x64.6
