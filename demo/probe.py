"""Check the dedicated free project with one small synthetic generation and embedding."""

import json

from google.genai import types

from botmerge.discovery import Page
from botmerge.inference import Gemini, understand
from botmerge.settings import gemini_key


def main():
    if not gemini_key():
        print("Unavailable: BOTMERGE_GEMINI_API_KEY is unset. No provider requests made.")
        return 2
    model = Gemini()
    try:
        # Look up both exact resources; do not infer entitlement from listing alone.
        embedding = "gemini-embedding-2"
        for name in [model.model, embedding]:
            metadata = model.client.models.get(model=name)
            print(
                json.dumps({"resource": metadata.name, "input_limit": metadata.input_token_limit})
            )
        page = Page(
            "Synthetic shop", ("The shop publishes stock counts.",), "fixture:shop", "probe"
        )
        profile = understand(model, page)
        response = model.client.models.embed_content(
            model=embedding,
            contents=page.passages[0],
            config=types.EmbedContentConfig(output_dimensionality=768),
        )
        if not response.embeddings or not response.embeddings[0].values:
            raise ValueError("Empty embedding")
        print(
            json.dumps(
                {
                    "validated_journeys": len(profile.journeys),
                    "embedding_dimensions": len(response.embeddings[0].values),
                    "inference": model.usage,
                }
            )
        )
        return 0
    except Exception:  # noqa: BLE001 -- never print provider request data
        print("Probe failed. Verify model access, unpaid quota, and schema support.")
        return 1
    finally:
        model.client.close()


if __name__ == "__main__":
    raise SystemExit(main())
