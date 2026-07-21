# SpatialMind architecture

## Request flow

`Phone video → upload API → reconstruction job → scene assets + measurements → viewer and assistant`

The API is intentionally the only boundary the frontend relies on. Reconstruction workers write a model manifest and detected-object records; GPT receives this structured context instead of raw video, enabling answers that are grounded in a measured scene.

## Production pipeline

1. Validate and store uploads in object storage.
2. Extract sharp, diverse video frames with OpenCV.
3. Reconstruct sparse/dense geometry using COLMAP and refine or mesh it with Open3D.
4. Run a versioned YOLO model on selected frames and fuse detections into 3D coordinates.
5. Persist a room graph (walls, openings, object footprints, free-space polygons) in PostgreSQL.
6. Provide the graph to the OpenAI Responses API for summaries, placement advice, and report copy.

## Interfaces

- `/upload` accepts only bounded video uploads.
- `/reconstruct` represents an asynchronous job; the demo resolves immediately.
- `/model/{id}` returns model metadata and asset location.
- `/objects/{id}` returns typed detections with 3D dimensions and locations.
- `/chat` accepts an identifier and question, then uses the room graph as the grounding layer.
