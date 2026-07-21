# Local spatial AI

SpatialMind currently uses the local Ollama model configured by the backend (default: `qwen2.5:3b`). No OpenAI API key is required for the MVP.

The assistant receives compact persisted scene facts: reconstruction-unit bounds, confirmed object detections, the schematic-floor-plan limitations, and observations. It must not infer room facts from a question alone.

Important safety rule: uncalibrated COLMAP output uses **reconstruction units**, never metres. The backend prompt and output guard preserve that distinction before a reply reaches the user.

This directory is reserved for future provider adapters and prompt assets. Any future provider must retain the same scene-grounding and uncertainty rules.
