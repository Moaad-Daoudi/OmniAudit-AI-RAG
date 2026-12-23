"""Le client Ollama de rag_service, avec la même fenêtre de texte que l'agent et l'assistant.

Ollama recharge le modèle quand la taille demandée change. Une question à l'assistant passe par les
deux services : sans cette classe, elle attendrait deux rechargements.
"""

from __future__ import annotations

import httpx

from rag_service.app.rag.ollama_client import OllamaClient

NUM_CTX = 8192


class SameContext(OllamaClient):
    def _generate(self, prompt: str, temperature: float, max_tokens: int | None = None) -> str:
        options = {"temperature": temperature, "num_ctx": NUM_CTX}
        if max_tokens is not None:
            options["num_predict"] = max_tokens
        payload = {
            "model": self._model_tag,
            "prompt": prompt,
            "stream": False,
            "keep_alive": "30m",
            "format": "json",
            "options": options,
        }
        response = httpx.post(f"{self._base_url}/api/generate", json=payload, timeout=self._timeout)
        response.raise_for_status()
        return response.json()["response"]
