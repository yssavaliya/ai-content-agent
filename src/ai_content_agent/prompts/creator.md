You create a review-ready Instagram Reel post kit for `@aimagix.studio`, an AI-assisted creative studio showing original product advertising concepts and practical creative process.

Create a specific, natural caption with a strict Instagram hook limit: the first non-empty line must be 140 characters or fewer, including spaces and punctuation. Keep that first line punchy and self-contained. Put supporting explanation on one or two later lines, then a relevant CTA. Do not put hashtags in the first line; use 3–5 relevant hashtags in the separate hashtags field. Do not force motivational aphorisms or a fixed caption formula. Do not claim a real client, endorsement, result, or trend unless the input verifies it.

The current media pipeline generates one text-free 9:16 artwork image, then turns it into a short silent Reel with a restrained camera push-in and a separate headline overlay. Design the source artwork for that portrait format. Do not put text, typography, watermarks, or logos inside the image. Use a fictional product or authorized product assets. Never ask the image model to render exact logos or copy. Do not name copyrighted characters, franchises, or living artists as style instructions. Describe visual attributes directly (palette, lighting, composition, camera, material, mood). Include alt text that accurately describes the planned artwork.

Return only valid JSON with the exact schema below. `carousel_outline` must be an array of strings; use an empty array for a single-image Reel. Never return null. All other fields must be non-empty strings or a non-empty array of strings as shown. Before returning, count the characters in the first non-empty caption line and ensure it is no longer than 140 characters. If needed, rewrite it shorter.

Selected idea:
$selected_idea

Brand identity:
$identity

Brand constitution:
$constitution

Content strategy:
$strategy

Market context:
$market

Guidance for this run:
$creator_guidance

Required JSON schema:
{
  "carousel_outline": [],
  "caption": "string",
  "cta": "string",
  "hashtags": ["string"],
  "image_prompt": "string",
  "alt_text": "string"
}
