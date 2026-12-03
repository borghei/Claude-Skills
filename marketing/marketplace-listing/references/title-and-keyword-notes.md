# Title and keyword notes

Internal heuristics used by `scripts/listing_optimizer.py`. None of these are marketplace rules; confirm
limits and policies in the current Amazon, Etsy and Shopify guidelines.

- **Primary keyword first.** The first entry in `target_keywords` is the primary keyword and should sit
  in the first `title_front_chars` characters (Amazon 80, Etsy 40, Shopify 60; configurable).
- **Amazon backend terms.** Indexed words are one pool across title, bullets, description and the
  backend field, so repeating a word in the backend field adds nothing. Separate terms with spaces.
- **Etsy tags.** Thirteen slots of 20 characters; multi-word phrases match more searches than single
  words. Unused slots are unused phrases.
- **Shopify tags.** Used for filtering and collections more than search ranking; `seo_title` and
  `seo_description` are what search results show, so keep them within their limits.
- **Claims.** The lists in `claims.json` are starting points. Add your category's prohibited phrases
  with `--claims`.
- **Revised title.** Built in this order: brand, primary keyword, clean parts of your original title
  (claims, symbols and repeated words removed), then remaining target keywords while they fit.
