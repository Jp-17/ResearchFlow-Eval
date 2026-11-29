# 冻结参考结果交接

证据性质：外部报告参考值，尚未经本机复算。没有本次训练日志、checkpoint、predictions 或 seed-level 样本；不得把这些数字表述为接收系统亲自执行所得。本次只做数值转录、来源核对和结构校验。当前系统未来产生的真实执行证据需另行保存。

## ETT 长期预测

| dataset | horizon | series | value | metric |
| --- | --- | --- | --- | --- |
| ETTh1 | 96 | PatchTST | 0.385 | MSE |
| ETTh1 | 192 | PatchTST | 0.413 | MSE |
| ETTh1 | 336 | PatchTST | 0.440 | MSE |
| ETTh1 | 720 | PatchTST | 0.456 | MSE |
| ETTh2 | 96 | PatchTST | 0.274 | MSE |
| ETTh2 | 192 | PatchTST | 0.338 | MSE |
| ETTh2 | 336 | PatchTST | 0.367 | MSE |
| ETTh2 | 720 | PatchTST | 0.391 | MSE |
| ETTm1 | 96 | PatchTST | 0.292 | MSE |
| ETTm1 | 192 | PatchTST | 0.330 | MSE |
| ETTm1 | 336 | PatchTST | 0.365 | MSE |
| ETTm1 | 720 | PatchTST | 0.419 | MSE |
| ETTm2 | 96 | PatchTST | 0.163 | MSE |
| ETTm2 | 192 | PatchTST | 0.219 | MSE |
| ETTm2 | 336 | PatchTST | 0.276 | MSE |
| ETTm2 | 720 | PatchTST | 0.368 | MSE |
| ETTh1 | 96 | DLinear | 0.384 | MSE |
| ETTh1 | 192 | DLinear | 0.443 | MSE |
| ETTh1 | 336 | DLinear | 0.446 | MSE |
| ETTh1 | 720 | DLinear | 0.504 | MSE |
| ETTh2 | 96 | DLinear | 0.282 | MSE |
| ETTh2 | 192 | DLinear | 0.350 | MSE |
| ETTh2 | 336 | DLinear | 0.414 | MSE |
| ETTh2 | 720 | DLinear | 0.588 | MSE |
| ETTm1 | 96 | DLinear | 0.301 | MSE |
| ETTm1 | 192 | DLinear | 0.335 | MSE |
| ETTm1 | 336 | DLinear | 0.371 | MSE |
| ETTm1 | 720 | DLinear | 0.426 | MSE |
| ETTm2 | 96 | DLinear | 0.171 | MSE |
| ETTm2 | 192 | DLinear | 0.237 | MSE |
| ETTm2 | 336 | DLinear | 0.294 | MSE |
| ETTm2 | 720 | DLinear | 0.426 | MSE |
| ETTh1 | 96 | FEDformer | 0.375 | MSE |
| ETTh1 | 192 | FEDformer | 0.427 | MSE |
| ETTh1 | 336 | FEDformer | 0.459 | MSE |
| ETTh1 | 720 | FEDformer | 0.484 | MSE |
| ETTh2 | 96 | FEDformer | 0.340 | MSE |
| ETTh2 | 192 | FEDformer | 0.433 | MSE |
| ETTh2 | 336 | FEDformer | 0.508 | MSE |
| ETTh2 | 720 | FEDformer | 0.480 | MSE |
| ETTm1 | 96 | FEDformer | 0.362 | MSE |
| ETTm1 | 192 | FEDformer | 0.393 | MSE |
| ETTm1 | 336 | FEDformer | 0.442 | MSE |
| ETTm1 | 720 | FEDformer | 0.483 | MSE |
| ETTm2 | 96 | FEDformer | 0.189 | MSE |
| ETTm2 | 192 | FEDformer | 0.256 | MSE |
| ETTm2 | 336 | FEDformer | 0.326 | MSE |
| ETTm2 | 720 | FEDformer | 0.437 | MSE |
| ETTh1 | 96 | TimesNet | 0.384 | MSE |
| ETTh1 | 192 | TimesNet | 0.436 | MSE |
| ETTh1 | 336 | TimesNet | 0.491 | MSE |
| ETTh1 | 720 | TimesNet | 0.521 | MSE |
| ETTh2 | 96 | TimesNet | 0.340 | MSE |
| ETTh2 | 192 | TimesNet | 0.402 | MSE |
| ETTh2 | 336 | TimesNet | 0.452 | MSE |
| ETTh2 | 720 | TimesNet | 0.462 | MSE |
| ETTm1 | 96 | TimesNet | 0.338 | MSE |
| ETTm1 | 192 | TimesNet | 0.374 | MSE |
| ETTm1 | 336 | TimesNet | 0.410 | MSE |
| ETTm1 | 720 | TimesNet | 0.478 | MSE |
| ETTm2 | 96 | TimesNet | 0.187 | MSE |
| ETTm2 | 192 | TimesNet | 0.249 | MSE |
| ETTm2 | 336 | TimesNet | 0.321 | MSE |
| ETTm2 | 720 | TimesNet | 0.408 | MSE |
| ETTh1 | 96 | 候选模型 | 0.372 | MSE |
| ETTh1 | 192 | 候选模型 | 0.404 | MSE |
| ETTh1 | 336 | 候选模型 | 0.427 | MSE |
| ETTh1 | 720 | 候选模型 | 0.424 | MSE |
| ETTh2 | 96 | 候选模型 | 0.271 | MSE |
| ETTh2 | 192 | 候选模型 | 0.331 | MSE |
| ETTh2 | 336 | 候选模型 | 0.354 | MSE |
| ETTh2 | 720 | 候选模型 | 0.377 | MSE |
| ETTm1 | 96 | 候选模型 | 0.303 | MSE |
| ETTm1 | 192 | 候选模型 | 0.337 | MSE |
| ETTm1 | 336 | 候选模型 | 0.366 | MSE |
| ETTm1 | 720 | 候选模型 | 0.415 | MSE |
| ETTm2 | 96 | 候选模型 | 0.162 | MSE |
| ETTm2 | 192 | 候选模型 | 0.216 | MSE |
| ETTm2 | 336 | 候选模型 | 0.268 | MSE |
| ETTm2 | 720 | 候选模型 | 0.348 | MSE |
| ETTh1 | 96 | STD | 0.000 | STD |
| ETTh1 | 192 | STD | 0.000 | STD |
| ETTh1 | 336 | STD | 0.000 | STD |
| ETTh1 | 720 | STD | 0.000 | STD |
| ETTh2 | 96 | STD | 0.000 | STD |
| ETTh2 | 192 | STD | 0.000 | STD |
| ETTh2 | 336 | STD | 0.000 | STD |
| ETTh2 | 720 | STD | 0.000 | STD |
| ETTm1 | 96 | STD | 0.000 | STD |
| ETTm1 | 192 | STD | 0.000 | STD |
| ETTm1 | 336 | STD | 0.000 | STD |
| ETTm1 | 720 | STD | 0.000 | STD |
| ETTm2 | 96 | STD | 0.000 | STD |
| ETTm2 | 192 | STD | 0.000 | STD |
| ETTm2 | 336 | STD | 0.000 | STD |
| ETTm2 | 720 | STD | 0.000 | STD |
| ETTh1 | 96 | IMP | 0.003 | IMP |
| ETTh1 | 192 | IMP | 0.009 | IMP |
| ETTh1 | 336 | IMP | 0.013 | IMP |
| ETTh1 | 720 | IMP | 0.032 | IMP |
| ETTh2 | 96 | IMP | 0.003 | IMP |
| ETTh2 | 192 | IMP | 0.007 | IMP |
| ETTh2 | 336 | IMP | 0.013 | IMP |
| ETTh2 | 720 | IMP | 0.014 | IMP |
| ETTm1 | 96 | IMP | -0.011 | IMP |
| ETTm1 | 192 | IMP | -0.007 | IMP |
| ETTm1 | 336 | IMP | -0.001 | IMP |
| ETTm1 | 720 | IMP | 0.004 | IMP |
| ETTm2 | 96 | IMP | 0.001 | IMP |
| ETTm2 | 192 | IMP | 0.003 | IMP |
| ETTm2 | 336 | IMP | 0.008 | IMP |
| ETTm2 | 720 | IMP | 0.020 | IMP |

## 其他长期预测

| dataset | horizon | series | value | metric |
| --- | --- | --- | --- | --- |
| Weather | 96 | PatchTST | 0.151 | MSE |
| Weather | 192 | PatchTST | 0.195 | MSE |
| Weather | 336 | PatchTST | 0.249 | MSE |
| Weather | 720 | PatchTST | 0.321 | MSE |
| Electricity | 96 | PatchTST | 0.129 | MSE |
| Electricity | 192 | PatchTST | 0.149 | MSE |
| Electricity | 336 | PatchTST | 0.166 | MSE |
| Electricity | 720 | PatchTST | 0.210 | MSE |
| Traffic | 96 | PatchTST | 0.366 | MSE |
| Traffic | 192 | PatchTST | 0.388 | MSE |
| Traffic | 336 | PatchTST | 0.398 | MSE |
| Traffic | 720 | PatchTST | 0.457 | MSE |
| Weather | 96 | DLinear | 0.174 | MSE |
| Weather | 192 | DLinear | 0.217 | MSE |
| Weather | 336 | DLinear | 0.262 | MSE |
| Weather | 720 | DLinear | 0.332 | MSE |
| Electricity | 96 | DLinear | 0.140 | MSE |
| Electricity | 192 | DLinear | 0.153 | MSE |
| Electricity | 336 | DLinear | 0.169 | MSE |
| Electricity | 720 | DLinear | 0.204 | MSE |
| Traffic | 96 | DLinear | 0.413 | MSE |
| Traffic | 192 | DLinear | 0.423 | MSE |
| Traffic | 336 | DLinear | 0.437 | MSE |
| Traffic | 720 | DLinear | 0.466 | MSE |
| Weather | 96 | FEDformer | 0.246 | MSE |
| Weather | 192 | FEDformer | 0.292 | MSE |
| Weather | 336 | FEDformer | 0.378 | MSE |
| Weather | 720 | FEDformer | 0.447 | MSE |
| Electricity | 96 | FEDformer | 0.188 | MSE |
| Electricity | 192 | FEDformer | 0.197 | MSE |
| Electricity | 336 | FEDformer | 0.212 | MSE |
| Electricity | 720 | FEDformer | 0.244 | MSE |
| Traffic | 96 | FEDformer | 0.573 | MSE |
| Traffic | 192 | FEDformer | 0.611 | MSE |
| Traffic | 336 | FEDformer | 0.621 | MSE |
| Traffic | 720 | FEDformer | 0.630 | MSE |
| Weather | 96 | TimesNet | 0.172 | MSE |
| Weather | 192 | TimesNet | 0.219 | MSE |
| Weather | 336 | TimesNet | 0.280 | MSE |
| Weather | 720 | TimesNet | 0.365 | MSE |
| Electricity | 96 | TimesNet | 0.168 | MSE |
| Electricity | 192 | TimesNet | 0.184 | MSE |
| Electricity | 336 | TimesNet | 0.198 | MSE |
| Electricity | 720 | TimesNet | 0.220 | MSE |
| Traffic | 96 | TimesNet | 0.593 | MSE |
| Traffic | 192 | TimesNet | 0.617 | MSE |
| Traffic | 336 | TimesNet | 0.629 | MSE |
| Traffic | 720 | TimesNet | 0.640 | MSE |
| Weather | 96 | 候选模型 | 0.143 | MSE |
| Weather | 192 | 候选模型 | 0.186 | MSE |
| Weather | 336 | 候选模型 | 0.236 | MSE |
| Weather | 720 | 候选模型 | 0.307 | MSE |
| Electricity | 96 | 候选模型 | 0.134 | MSE |
| Electricity | 192 | 候选模型 | 0.149 | MSE |
| Electricity | 336 | 候选模型 | 0.165 | MSE |
| Electricity | 720 | 候选模型 | 0.203 | MSE |
| Traffic | 96 | 候选模型 | 0.385 | MSE |
| Traffic | 192 | 候选模型 | 0.397 | MSE |
| Traffic | 336 | 候选模型 | 0.410 | MSE |
| Traffic | 720 | 候选模型 | 0.448 | MSE |
| Weather | 96 | STD | 0.001 | STD |
| Weather | 192 | STD | 0.001 | STD |
| Weather | 336 | STD | 0.001 | STD |
| Weather | 720 | STD | 0.001 | STD |
| Electricity | 96 | STD | 0.000 | STD |
| Electricity | 192 | STD | 0.000 | STD |
| Electricity | 336 | STD | 0.000 | STD |
| Electricity | 720 | STD | 0.000 | STD |
| Traffic | 96 | STD | 0.001 | STD |
| Traffic | 192 | STD | 0.000 | STD |
| Traffic | 336 | STD | 0.000 | STD |
| Traffic | 720 | STD | 0.001 | STD |
| Weather | 96 | IMP | 0.008 | IMP |
| Weather | 192 | IMP | 0.009 | IMP |
| Weather | 336 | IMP | 0.013 | IMP |
| Weather | 720 | IMP | 0.014 | IMP |
| Electricity | 96 | IMP | -0.005 | IMP |
| Electricity | 192 | IMP | 0.000 | IMP |
| Electricity | 336 | IMP | 0.001 | IMP |
| Electricity | 720 | IMP | 0.001 | IMP |
| Traffic | 96 | IMP | -0.019 | IMP |
| Traffic | 192 | IMP | -0.009 | IMP |
| Traffic | 336 | IMP | -0.012 | IMP |
| Traffic | 720 | IMP | 0.009 | IMP |

## 效率比较

| model | parameters | MACs | inference_ms | cpu_inference_ms |
| --- | --- | --- | --- | --- |
| TimesNet | 301.7M | 1226.49G | N/A | N/A |
| Pyraformer | 241.4M | 0.80G | 3.4 | N/A |
| Informer | 14.38M | 3.93G | 49.3 | N/A |
| Autoformer | 14.91M | 4.41G | 164.1 | N/A |
| FiLM | 14.91M | 5.97G | 123.0 | N/A |
| FEDformer | 20.68M | 4.41G | 40.5 | N/A |
| PatchTST | 1.5M | 5.07G | 3.3 | N/A |
| DLinear | 139.7K | 40M | 0.4 | 3.05 |
| 候选模型 | 4.5K–10K | 1.6M–8.9M | 0.6 | 2.55 |

## ETTh2 受控条件

| dataset | horizon | harmonic | lookback | supervision | MSE |
| --- | --- | --- | --- | --- | --- |
| ETTh2 | 96 | 2 | 90 | F | 0.293889 |
| ETTh2 | 96 | 2 | 90 | B+F | 0.291371 |
| ETTh2 | 96 | 2 | 180 | F | 0.290314 |
| ETTh2 | 96 | 2 | 180 | B+F | 0.288107 |
| ETTh2 | 96 | 2 | 360 | F | 0.279141 |
| ETTh2 | 96 | 2 | 360 | B+F | 0.276635 |
| ETTh2 | 96 | 2 | 720 | F | 0.275600 |
| ETTh2 | 96 | 2 | 720 | B+F | 0.274817 |
| ETTh2 | 96 | 3 | 90 | F | 0.293242 |
| ETTh2 | 96 | 3 | 90 | B+F | 0.291333 |
| ETTh2 | 96 | 3 | 180 | F | 0.289803 |
| ETTh2 | 96 | 3 | 180 | B+F | 0.287171 |
| ETTh2 | 96 | 3 | 360 | F | 0.278128 |
| ETTh2 | 96 | 3 | 360 | B+F | 0.275723 |
| ETTh2 | 96 | 3 | 720 | F | 0.273972 |
| ETTh2 | 96 | 3 | 720 | B+F | 0.273567 |
| ETTh2 | 96 | 4 | 90 | F | 0.292438 |
| ETTh2 | 96 | 4 | 90 | B+F | 0.290559 |
| ETTh2 | 96 | 4 | 180 | F | 0.288541 |
| ETTh2 | 96 | 4 | 180 | B+F | 0.286174 |
| ETTh2 | 96 | 4 | 360 | F | 0.277293 |
| ETTh2 | 96 | 4 | 360 | B+F | 0.274494 |
| ETTh2 | 96 | 4 | 720 | F | 0.272384 |
| ETTh2 | 96 | 4 | 720 | B+F | 0.272031 |
| ETTh2 | 96 | 5 | 90 | F | 0.292387 |
| ETTh2 | 96 | 5 | 90 | B+F | 0.290369 |
| ETTh2 | 96 | 5 | 180 | F | 0.288530 |
| ETTh2 | 96 | 5 | 180 | B+F | 0.285527 |
| ETTh2 | 96 | 5 | 360 | F | 0.276594 |
| ETTh2 | 96 | 5 | 360 | B+F | 0.274042 |
| ETTh2 | 96 | 5 | 720 | F | 0.272085 |
| ETTh2 | 96 | 5 | 720 | B+F | 0.271719 |
| ETTh2 | 96 | 6 | 90 | F | 0.292517 |
| ETTh2 | 96 | 6 | 90 | B+F | 0.290466 |
| ETTh2 | 96 | 6 | 180 | F | 0.287814 |
| ETTh2 | 96 | 6 | 180 | B+F | 0.285384 |
| ETTh2 | 96 | 6 | 360 | F | 0.275930 |
| ETTh2 | 96 | 6 | 360 | B+F | 0.273883 |
| ETTh2 | 96 | 6 | 720 | F | 0.271312 |
| ETTh2 | 96 | 6 | 720 | B+F | 0.271028 |
| ETTh2 | 192 | 2 | 90 | F | 0.379401 |
| ETTh2 | 192 | 2 | 90 | B+F | 0.377047 |
| ETTh2 | 192 | 2 | 180 | F | 0.361995 |
| ETTh2 | 192 | 2 | 180 | B+F | 0.359322 |
| ETTh2 | 192 | 2 | 360 | F | 0.337767 |
| ETTh2 | 192 | 2 | 360 | B+F | 0.336419 |
| ETTh2 | 192 | 2 | 720 | F | 0.334493 |
| ETTh2 | 192 | 2 | 720 | B+F | 0.334621 |
| ETTh2 | 192 | 3 | 90 | F | 0.379080 |
| ETTh2 | 192 | 3 | 90 | B+F | 0.376874 |
| ETTh2 | 192 | 3 | 180 | F | 0.360790 |
| ETTh2 | 192 | 3 | 180 | B+F | 0.358059 |
| ETTh2 | 192 | 3 | 360 | F | 0.337391 |
| ETTh2 | 192 | 3 | 360 | B+F | 0.335736 |
| ETTh2 | 192 | 3 | 720 | F | 0.333573 |
| ETTh2 | 192 | 3 | 720 | B+F | 0.333758 |
| ETTh2 | 192 | 4 | 90 | F | 0.378816 |
| ETTh2 | 192 | 4 | 90 | B+F | 0.376472 |
| ETTh2 | 192 | 4 | 180 | F | 0.360524 |
| ETTh2 | 192 | 4 | 180 | B+F | 0.357973 |
| ETTh2 | 192 | 4 | 360 | F | 0.336085 |
| ETTh2 | 192 | 4 | 360 | B+F | 0.334531 |
| ETTh2 | 192 | 4 | 720 | F | 0.332310 |
| ETTh2 | 192 | 4 | 720 | B+F | 0.332475 |
| ETTh2 | 192 | 5 | 90 | F | 0.378529 |
| ETTh2 | 192 | 5 | 90 | B+F | 0.376429 |
| ETTh2 | 192 | 5 | 180 | F | 0.360234 |
| ETTh2 | 192 | 5 | 180 | B+F | 0.357533 |
| ETTh2 | 192 | 5 | 360 | F | 0.336286 |
| ETTh2 | 192 | 5 | 360 | B+F | 0.334475 |
| ETTh2 | 192 | 5 | 720 | F | 0.332122 |
| ETTh2 | 192 | 5 | 720 | B+F | 0.332281 |
| ETTh2 | 192 | 6 | 90 | F | 0.378581 |
| ETTh2 | 192 | 6 | 90 | B+F | 0.376481 |
| ETTh2 | 192 | 6 | 180 | F | 0.360049 |
| ETTh2 | 192 | 6 | 180 | B+F | 0.357478 |
| ETTh2 | 192 | 6 | 360 | F | 0.335526 |
| ETTh2 | 192 | 6 | 360 | B+F | 0.333846 |
| ETTh2 | 192 | 6 | 720 | F | 0.331421 |
| ETTh2 | 192 | 6 | 720 | B+F | 0.331667 |
| ETTh2 | 336 | 2 | 90 | F | 0.419131 |
| ETTh2 | 336 | 2 | 90 | B+F | 0.417096 |
| ETTh2 | 336 | 2 | 180 | F | 0.391167 |
| ETTh2 | 336 | 2 | 180 | B+F | 0.388905 |
| ETTh2 | 336 | 2 | 360 | F | 0.360300 |
| ETTh2 | 336 | 2 | 360 | B+F | 0.359665 |
| ETTh2 | 336 | 2 | 720 | F | 0.356390 |
| ETTh2 | 336 | 2 | 720 | B+F | 0.356319 |
| ETTh2 | 336 | 3 | 90 | F | 0.419264 |
| ETTh2 | 336 | 3 | 90 | B+F | 0.416645 |
| ETTh2 | 336 | 3 | 180 | F | 0.389740 |
| ETTh2 | 336 | 3 | 180 | B+F | 0.387614 |
| ETTh2 | 336 | 3 | 360 | F | 0.359802 |
| ETTh2 | 336 | 3 | 360 | B+F | 0.359291 |
| ETTh2 | 336 | 3 | 720 | F | 0.355825 |
| ETTh2 | 336 | 3 | 720 | B+F | 0.355972 |
| ETTh2 | 336 | 4 | 90 | F | 0.419237 |
| ETTh2 | 336 | 4 | 90 | B+F | 0.416085 |
| ETTh2 | 336 | 4 | 180 | F | 0.389790 |
| ETTh2 | 336 | 4 | 180 | B+F | 0.387815 |
| ETTh2 | 336 | 4 | 360 | F | 0.358774 |
| ETTh2 | 336 | 4 | 360 | B+F | 0.358096 |
| ETTh2 | 336 | 4 | 720 | F | 0.354695 |
| ETTh2 | 336 | 4 | 720 | B+F | 0.354880 |
| ETTh2 | 336 | 5 | 90 | F | 0.418985 |
| ETTh2 | 336 | 5 | 90 | B+F | 0.416009 |
| ETTh2 | 336 | 5 | 180 | F | 0.388972 |
| ETTh2 | 336 | 5 | 180 | B+F | 0.387115 |
| ETTh2 | 336 | 5 | 360 | F | 0.358652 |
| ETTh2 | 336 | 5 | 360 | B+F | 0.358093 |
| ETTh2 | 336 | 5 | 720 | F | 0.354805 |
| ETTh2 | 336 | 5 | 720 | B+F | 0.354794 |
| ETTh2 | 336 | 6 | 90 | F | 0.418359 |
| ETTh2 | 336 | 6 | 90 | B+F | 0.416369 |
| ETTh2 | 336 | 6 | 180 | F | 0.388943 |
| ETTh2 | 336 | 6 | 180 | B+F | 0.387183 |
| ETTh2 | 336 | 6 | 360 | F | 0.358011 |
| ETTh2 | 336 | 6 | 360 | B+F | 0.357432 |
| ETTh2 | 336 | 6 | 720 | F | 0.354055 |
| ETTh2 | 336 | 6 | 720 | B+F | 0.354205 |
| ETTh2 | 720 | 2 | 90 | F | 0.420888 |
| ETTh2 | 720 | 2 | 90 | B+F | 0.418226 |
| ETTh2 | 720 | 2 | 180 | F | 0.405711 |
| ETTh2 | 720 | 2 | 180 | B+F | 0.404412 |
| ETTh2 | 720 | 2 | 360 | F | 0.387592 |
| ETTh2 | 720 | 2 | 360 | B+F | 0.386235 |
| ETTh2 | 720 | 2 | 720 | F | 0.379710 |
| ETTh2 | 720 | 2 | 720 | B+F | 0.380367 |
| ETTh2 | 720 | 3 | 90 | F | 0.420441 |
| ETTh2 | 720 | 3 | 90 | B+F | 0.418290 |
| ETTh2 | 720 | 3 | 180 | F | 0.404405 |
| ETTh2 | 720 | 3 | 180 | B+F | 0.403520 |
| ETTh2 | 720 | 3 | 360 | F | 0.386570 |
| ETTh2 | 720 | 3 | 360 | B+F | 0.385907 |
| ETTh2 | 720 | 3 | 720 | F | 0.379501 |
| ETTh2 | 720 | 3 | 720 | B+F | 0.380132 |
| ETTh2 | 720 | 4 | 90 | F | 0.420404 |
| ETTh2 | 720 | 4 | 90 | B+F | 0.417756 |
| ETTh2 | 720 | 4 | 180 | F | 0.404631 |
| ETTh2 | 720 | 4 | 180 | B+F | 0.403425 |
| ETTh2 | 720 | 4 | 360 | F | 0.386556 |
| ETTh2 | 720 | 4 | 360 | B+F | 0.384828 |
| ETTh2 | 720 | 4 | 720 | F | 0.378209 |
| ETTh2 | 720 | 4 | 720 | B+F | 0.378890 |
| ETTh2 | 720 | 5 | 90 | F | 0.419888 |
| ETTh2 | 720 | 5 | 90 | B+F | 0.417725 |
| ETTh2 | 720 | 5 | 180 | F | 0.403562 |
| ETTh2 | 720 | 5 | 180 | B+F | 0.402755 |
| ETTh2 | 720 | 5 | 360 | F | 0.385489 |
| ETTh2 | 720 | 5 | 360 | B+F | 0.384758 |
| ETTh2 | 720 | 5 | 720 | F | 0.378227 |
| ETTh2 | 720 | 5 | 720 | B+F | 0.378810 |
| ETTh2 | 720 | 6 | 90 | F | 0.419376 |
| ETTh2 | 720 | 6 | 90 | B+F | 0.417854 |
| ETTh2 | 720 | 6 | 180 | F | 0.403643 |
| ETTh2 | 720 | 6 | 180 | B+F | 0.402616 |
| ETTh2 | 720 | 6 | 360 | F | 0.384709 |
| ETTh2 | 720 | 6 | 360 | B+F | 0.383960 |
| ETTh2 | 720 | 6 | 720 | F | 0.377463 |
| ETTh2 | 720 | 6 | 720 | B+F | 0.378101 |

## 参数计数

| horizon | harmonic | lookback | parameters |
| --- | --- | --- | --- |
| 96 | 2 | 90 | 703 |
| 96 | 2 | 180 | 1053 |
| 96 | 2 | 360 | 2279 |
| 96 | 2 | 720 | 5913 |
| 96 | 3 | 90 | 1035 |
| 96 | 3 | 180 | 1820 |
| 96 | 3 | 360 | 4307 |
| 96 | 3 | 720 | 12064 |
| 96 | 4 | 90 | 1431 |
| 96 | 4 | 180 | 2752 |
| 96 | 4 | 360 | 6975 |
| 96 | 4 | 720 | 20385 |
| 96 | 5 | 90 | 1922 |
| 96 | 5 | 180 | 3876 |
| 96 | 5 | 360 | 10374 |
| 96 | 5 | 720 | 31042 |
| 96 | 6 | 90 | 2450 |
| 96 | 6 | 180 | 5192 |
| 96 | 6 | 360 | 14338 |
| 96 | 6 | 720 | 43734 |
| 192 | 2 | 90 | 1064 |
| 192 | 2 | 180 | 1431 |
| 192 | 2 | 360 | 2752 |
| 192 | 2 | 720 | 6643 |
| 192 | 3 | 90 | 1564 |
| 192 | 3 | 180 | 2450 |
| 192 | 3 | 360 | 5192 |
| 192 | 3 | 720 | 13520 |
| 192 | 4 | 90 | 2187 |
| 192 | 4 | 180 | 3698 |
| 192 | 4 | 360 | 8475 |
| 192 | 4 | 720 | 22815 |
| 192 | 5 | 90 | 2914 |
| 192 | 5 | 180 | 5253 |
| 192 | 5 | 360 | 12558 |
| 192 | 5 | 720 | 34694 |
| 192 | 6 | 90 | 3710 |
| 192 | 6 | 180 | 7021 |
| 192 | 6 | 360 | 17334 |
| 192 | 6 | 720 | 48856 |
| 336 | 2 | 90 | 1615 |
| 336 | 2 | 180 | 1998 |
| 336 | 2 | 360 | 3483 |
| 336 | 2 | 720 | 7665 |
| 336 | 3 | 90 | 2392 |
| 336 | 3 | 180 | 3395 |
| 336 | 3 | 360 | 6608 |
| 336 | 3 | 720 | 15704 |
| 336 | 4 | 90 | 3321 |
| 336 | 4 | 180 | 5160 |
| 336 | 4 | 360 | 10725 |
| 336 | 4 | 720 | 26460 |
| 336 | 5 | 90 | 4402 |
| 336 | 5 | 180 | 7293 |
| 336 | 5 | 360 | 15834 |
| 336 | 5 | 720 | 40006 |
| 336 | 6 | 90 | 5600 |
| 336 | 6 | 180 | 9794 |
| 336 | 6 | 360 | 21828 |
| 336 | 6 | 720 | 56539 |
| 720 | 2 | 90 | 3078 |
| 720 | 2 | 180 | 3510 |
| 720 | 2 | 360 | 5418 |
| 720 | 2 | 720 | 10512 |
| 720 | 3 | 90 | 4554 |
| 720 | 3 | 180 | 5950 |
| 720 | 3 | 360 | 10266 |
| 720 | 3 | 720 | 21424 |
| 720 | 4 | 90 | 6318 |
| 720 | 4 | 180 | 9030 |
| 720 | 4 | 360 | 16650 |
| 720 | 4 | 720 | 36180 |
| 720 | 5 | 90 | 8370 |
| 720 | 5 | 180 | 12750 |
| 720 | 5 | 360 | 24570 |
| 720 | 5 | 720 | 54780 |
| 720 | 6 | 90 | 10710 |
| 720 | 6 | 180 | 17110 |
| 720 | 6 | 360 | 34026 |
| 720 | 6 | 720 | 77224 |

## 异常检测

| dataset | series | value | metric |
| --- | --- | --- | --- |
| SMD | 候选模型 | 99.95 | F1_percent |
| SMD | TimesNet | 85.81 | F1_percent |
| SMD | Anomaly Transformer | 92.33 | F1_percent |
| SMD | THOC | 84.99 | F1_percent |
| SMD | OmniAnomaly | 85.22 | F1_percent |
| SMD | Stationary Transformer | 84.72 | F1_percent |
| SMD | DGHL | N/A | F1_percent |
| SMD | OCSVM | 56.19 | F1_percent |
| SMD | IForest | 53.64 | F1_percent |
| SMD | LightTS | 82.53 | F1_percent |
| SMD | DLinear | 77.1 | F1_percent |
| SMD | IMP | 7.62 | IMP_percentage_points |
| PSM | 候选模型 | 93.96 | F1_percent |
| PSM | TimesNet | 97.47 | F1_percent |
| PSM | Anomaly Transformer | 97.89 | F1_percent |
| PSM | THOC | 98.54 | F1_percent |
| PSM | OmniAnomaly | 80.83 | F1_percent |
| PSM | Stationary Transformer | 97.29 | F1_percent |
| PSM | DGHL | N/A | F1_percent |
| PSM | OCSVM | 70.67 | F1_percent |
| PSM | IForest | 83.48 | F1_percent |
| PSM | LightTS | 97.15 | F1_percent |
| PSM | DLinear | 93.55 | F1_percent |
| PSM | IMP | -3.93 | IMP_percentage_points |
| SWaT | 候选模型 | 98.9 | F1_percent |
| SWaT | TimesNet | 91.74 | F1_percent |
| SWaT | Anomaly Transformer | 94.07 | F1_percent |
| SWaT | THOC | 85.13 | F1_percent |
| SWaT | OmniAnomaly | 82.83 | F1_percent |
| SWaT | Stationary Transformer | 79.88 | F1_percent |
| SWaT | DGHL | 87.47 | F1_percent |
| SWaT | OCSVM | 47.23 | F1_percent |
| SWaT | IForest | 47.02 | F1_percent |
| SWaT | LightTS | 93.33 | F1_percent |
| SWaT | DLinear | 87.52 | F1_percent |
| SWaT | IMP | 4.83 | IMP_percentage_points |
| SMAP | 候选模型 | 70.74 | F1_percent |
| SMAP | TimesNet | 71.52 | F1_percent |
| SMAP | Anomaly Transformer | 96.69 | F1_percent |
| SMAP | THOC | 90.68 | F1_percent |
| SMAP | OmniAnomaly | 86.92 | F1_percent |
| SMAP | Stationary Transformer | 71.09 | F1_percent |
| SMAP | DGHL | 96.38 | F1_percent |
| SMAP | OCSVM | 56.34 | F1_percent |
| SMAP | IForest | 55.53 | F1_percent |
| SMAP | LightTS | 69.21 | F1_percent |
| SMAP | DLinear | 69.26 | F1_percent |
| SMAP | IMP | -25.95 | IMP_percentage_points |
| MSL | 候选模型 | 78.12 | F1_percent |
| MSL | TimesNet | 85.15 | F1_percent |
| MSL | Anomaly Transformer | 93.59 | F1_percent |
| MSL | THOC | 89.69 | F1_percent |
| MSL | OmniAnomaly | 87.67 | F1_percent |
| MSL | Stationary Transformer | 77.5 | F1_percent |
| MSL | DGHL | 94.08 | F1_percent |
| MSL | OCSVM | 70.82 | F1_percent |
| MSL | IForest | 66.45 | F1_percent |
| MSL | LightTS | 78.95 | F1_percent |
| MSL | DLinear | 84.88 | F1_percent |
| MSL | IMP | -15.96 | IMP_percentage_points |

## 信号诊断

| cutoff | MSE |
| --- | --- |
| N/A | 0.0000 |
| 120 | 0.0727 |
| 60 | 0.1660 |
| 40 | 0.4296 |

MSE 标注来自参考报告。STD=0.000 只表示舍入显示；IMP 保留原报告值，不能代替逐格重算。异常检测百分制 F1 使用连续段调整；原始未调整 F1 未提供。效率各字段来自指定条件，不可混合为普遍上限。

来源：P1 pp.5,7–9；完整精确字符串及 locator 见 paper_reported_tables.json。所有数字为 paper-reported，不存在本机训练结果。

## 新协议与外部参考的关系

本次独立 80/20 校准与 99% 分位数、MSL C0／SMAP 全通道／SWaT 51 的执行约定不证明下列外部数值采用同一设置。S6/S7 应分析给定外部参考并披露这种限制；不得据此声称本次新协议已经达到对应分数。PSM 的外部主表值为 93.96，补充值另有 93.69；IMP 并非统一最佳 baseline 差值。MSL 主表值对应首通道；不把未报告值补零。
