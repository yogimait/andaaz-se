from typing import Literal, Optional
from pydantic import BaseModel, Field


class Ingredient(BaseModel):
    name: str = Field(description="Ingredient name, e.g. 'Ghee' or 'Grated Carrots'")
    spoken_phrase: str = Field(
        description="Exact vague or spoken phrase from transcript, e.g. 'thoda sa ghee'"
    )
    estimated_quantity: str = Field(
        description="Concrete beginner-friendly measurement, e.g. '~2 tbsp' or '500 g'"
    )
    confidence: Literal["high", "medium", "low"] = Field(
        description="Confidence level based on visual clarity"
    )
    visual_evidence: str = Field(
        description="What the video frame showed to justify the estimate"
    )
    spoken_timestamp_sec: float = Field(
        description="Timestamp in seconds when the cook spoke about this ingredient"
    )
    action_timestamp_sec: float = Field(
        description="Peak-action timestamp in seconds where the ingredient is visibly added"
    )
    sync_offset_sec: float = Field(
        description="action_timestamp_sec minus spoken_timestamp_sec (negative means action happened before speech)"
    )
    evidence_frame_key: str = Field(
        description="S3 key (or local path) of the clearest keyframe showing this ingredient"
    )


class RecipeStep(BaseModel):
    step_number: int = Field(description="1-based step number")
    title: str = Field(
        description="Short action title, e.g. 'Sauté carrots until moisture evaporates'"
    )
    instruction: str = Field(
        description="Clear, beginner-friendly instruction in plain English"
    )
    original_quote: str = Field(
        description="Original Hinglish/Hindi spoken quote from the transcript"
    )
    visual_checkpoint: str = Field(
        description="Exact colour, texture, or consistency cue a beginner should look for"
    )
    start_sec: float = Field(description="Start timestamp in seconds for this step")
    end_sec: float = Field(description="End timestamp in seconds for this step")
    action_timestamp_sec: float = Field(
        description="Best timestamp in seconds to jump the video player to"
    )
    sync_offset_sec: float = Field(
        description="Offset in seconds between speech and visual peak"
    )
    keyframe_s3_key: str = Field(
        description="S3 key (or local path) of the frame showing this visual checkpoint"
    )


class AndaazRecipe(BaseModel):
    dish_name: str = Field(description="Name of the dish being cooked")
    prep_and_cook_estimate: str = Field(
        description="Estimated total cooking time, e.g. '35-45 mins'"
    )
    servings_estimate: str = Field(
        description="Estimated servings, e.g. '4 servings'"
    )
    summary: str = Field(
        description="2-sentence overview of the dish and cooking style"
    )
    ingredients: list[Ingredient]
    steps: list[RecipeStep]
    beginner_warnings: list[str] = Field(
        description="3-5 common mistakes a first-timer should avoid"
    )


class QAResponse(BaseModel):
    answer: str = Field(
        description="Helpful, concise answer grounded strictly in the recipe and visual checkpoints"
    )
    referenced_timestamp_sec: Optional[float] = Field(
        default=None,
        description="Relevant video timestamp in seconds if applicable",
    )
