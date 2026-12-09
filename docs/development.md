# Developer guide

Follow one forest through the application:

| Stage | Entry points | What to check |
|---|---|---|
| Select | [Streamlit app](../app.py), [globe](../components/globe/index.html), [geometry](../ui/geo.py) | The browser sends the boundary; navigating the globe does not start detection. |
| Search | [Imagery pipeline](../pipeline/imagery.py) | Group scenes by satellite and UTC day. Use the scene-classification layer to measure shared clear coverage inside the forest, not across the entire satellite tile. |
| Predict | [Band preprocessing](../pipeline/s2.py), [U-Net](../models/unet.py), [inference](../src/inference.py) | Apply the processing-baseline reflectance offset before normalization. Predict at native resolution in overlapping tiles, not on a resized basemap. |
| Measure | [Change accounting](../pipeline/change.py), [comparison view](../ui/compare.py) | Only compare valid pixels on a common 10 m UTM grid. A 10 by 10 pixel patch is exactly one hectare. |
| Persist | [Store](../pipeline/store.py), [monitor](../pipeline/monitor.py) | Recompute totals from the saved raster on reopen. Repeated checks with the same inputs should not duplicate work. |

## Training and evaluation

The [region definitions](../tools/regions.py) assign 31 regions to training, five to validation, and seven to testing. [Dataset building](../tools/build_dataset.py) pairs satellite reflectance with WorldCover labels. [Training](../train.py) selects a checkpoint and decision threshold using validation regions, not test regions. [Evaluation](../tools/evaluate.py) reports held-out segmentation and change metrics.

Use `python train.py --smoke` to exercise the loop with synthetic data rather than train a model for real detections. See [configuration](../config.yaml) for model dimensions, training settings, and device selection. To investigate a weak region, compare its strict and 30 m tolerance recall in the generated model card before changing the model.

## Tests

Install the requirements as described in the [README](../README.md#train-and-evaluate-the-model), then run `python -m pytest tests -q`. The [tests](../tests/) cover model input and output shapes, change accounting, save/reopen integrity, and monitoring retries and deduplication. They do not measure performance on new forest regions.
