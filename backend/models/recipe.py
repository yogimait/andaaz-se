"""Pydantic v2 schemas for the Andaaz Se recipe contract.

Matches backend/docs/Data-Model.md and backend/mocks/mock_recipe.json field-for-field.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class Ingredient(BaseModel):
    raw_colloquial_phrase: str = Field(
        description="Exact vague or colloquial Hinglish phrase from transcript, e.g. 'thoda sa namak'"
    )
    standard_name: str = Field(
        description="Standardized English ingredient name, e.g. 'salt' or 'ghee'"
    )
    estimated_metric_value: float = Field(
        gt=0.0,
        description="Concrete positive numeric estimate in metric_unit (must be > 0), e.g. 3.5 or 30.0",
    )
    metric_unit: str = Field(
        description="Metric unit for estimated_metric_value, e.g. 'g' or 'ml'"
    )
    confidence_score: float = Field(
        ge=0.0,
        le=1.0,
        description="Confidence score between 0.0 and 1.0 based on visual clarity",
    )
    source_timestamp_seconds: float = Field(
        description="Timestamp in seconds where the ingredient or action was observed"
    )
    visual_evidence_frame_key: str = Field(
        description="S3 key of the clearest keyframe proving this ingredient, e.g. 'frames/{job_id}/t_42.jpg'"
    )


class Checkpoint(BaseModel):
    timestamp_seconds: float = Field(
        description="Best timestamp in seconds showing this visual doneness checkpoint"
    )
    state_description: str = Field(
        description="Plain-English description of colour, texture, or pan state to look for"
    )
    colloquial_trigger: str = Field(
        description="Original Hinglish/Hindi visual cue spoken by the cook"
    )
    frame_key: str = Field(
        description="S3 key of the frame showing this checkpoint, e.g. 'frames/{job_id}/t_58.jpg'"
    )


class RecipeStep(BaseModel):
    step_number: int = Field(description="1-based step number")
    title: str = Field(description="Short action title for this cooking step")
    instruction_text: str = Field(
        description="Clear, beginner-friendly instruction in plain English"
    )
    start_timestamp: float = Field(description="Start timestamp in seconds for this step")
    end_timestamp: float = Field(description="End timestamp in seconds for this step")
    checkpoints: list[Checkpoint] = Field(
        default_factory=list,
        description="Visual doneness checkpoints within this step",
    )


class TranscriptComparison(BaseModel):
    timestamp_seconds: float = Field(description="Timestamp in seconds of the utterance")
    raw_text: str = Field(description="Raw Hinglish transcript utterance")
    normalized_instruction: str = Field(
        description="Concrete normalized cooking instruction corresponding to raw_text"
    )


class AndaazRecipe(BaseModel):
    recipe_title: str = Field(description="Name of the dish being cooked")
    cuisine_region: str = Field(description="Regional cuisine, e.g. 'North Indian'")
    servings: int = Field(description="Estimated number of servings")
    prep_time_minutes: int = Field(description="Estimated preparation time in minutes")
    cook_time_minutes: int = Field(description="Estimated cooking time in minutes")
    ingredients: list[Ingredient] = Field(min_length=1)
    steps: list[RecipeStep] = Field(
        min_length=2,
        description="Ordered chronological cooking steps (at least 2, typically 4-8 distinct stages)",
    )
    raw_transcript_comparison: list[TranscriptComparison] = Field(
        default_factory=list,
        description="Side-by-side comparison of raw Hinglish utterances and normalized instructions",
    )
