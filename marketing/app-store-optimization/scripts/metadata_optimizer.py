#!/usr/bin/env python3
"""
Metadata optimization for App Store Optimization.
Checks your store listing against platform character limits, the Apple keyword-field rules and your
target keywords, and writes corrected values.

Usage:
    python3 metadata_optimizer.py listing.json
    python3 metadata_optimizer.py listing.json --format json

Input (JSON):
    {"platform": "apple" | "google" (also "ios" / "android"),
     "app_name": "TaskFlow",                      # optional: adds title options
     "metadata": {"title": "...", "subtitle": "...", "keywords": "a,b,c", "description": "..."},
     "target_keywords": ["task manager", "todo list"]}
Google fields: title, short_description, full_description ("description" is read as full_description).

Exit codes: 0 listing passes, 1 findings (over a limit, keyword-field waste, target keyword not
indexed, keyword stuffing), 2 unusable input.
"""

from typing import Dict, List, Any, Optional, Tuple
import re


class MetadataOptimizer:
    """Optimizes app store metadata for maximum discoverability and conversion."""

    # Platform-specific character limits
    CHAR_LIMITS = {
        'apple': {
            'title': 30,
            'subtitle': 30,
            'promotional_text': 170,
            'description': 4000,
            'keywords': 100,
            'whats_new': 4000
        },
        'google': {
            'title': 50,
            'short_description': 80,
            'full_description': 4000
        }
    }

    def __init__(self, platform: str = 'apple'):
        """
        Initialize metadata optimizer.

        Args:
            platform: 'apple' or 'google'
        """
        if platform not in ['apple', 'google']:
            raise ValueError("Platform must be 'apple' or 'google'")

        self.platform = platform
        self.limits = self.CHAR_LIMITS[platform]

    def optimize_title(
        self,
        app_name: str,
        target_keywords: List[str],
        include_brand: bool = True
    ) -> Dict[str, Any]:
        """
        Optimize app title with keyword integration.

        Args:
            app_name: Your app's brand name
            target_keywords: List of keywords to potentially include
            include_brand: Whether to include brand name

        Returns:
            Optimized title options with analysis
        """
        max_length = self.limits['title']

        title_options = []

        # Option 1: Brand name only
        if include_brand:
            option1 = app_name[:max_length]
            title_options.append({
                'title': option1,
                'length': len(option1),
                'remaining_chars': max_length - len(option1),
                'keywords_included': [],
                'strategy': 'brand_only',
                'pros': ['Maximum brand recognition', 'Clean and simple'],
                'cons': ['No keyword targeting', 'Lower discoverability']
            })

        # Option 2: Brand + Primary Keyword
        if target_keywords:
            primary_keyword = target_keywords[0]
            option2 = self._build_title_with_keywords(
                app_name,
                [primary_keyword],
                max_length
            )
            if option2:
                title_options.append({
                    'title': option2,
                    'length': len(option2),
                    'remaining_chars': max_length - len(option2),
                    'keywords_included': [primary_keyword],
                    'strategy': 'brand_plus_primary',
                    'pros': ['Targets main keyword', 'Maintains brand identity'],
                    'cons': ['Limited keyword coverage']
                })

        # Option 3: Brand + Multiple Keywords (if space allows)
        if len(target_keywords) > 1:
            option3 = self._build_title_with_keywords(
                app_name,
                target_keywords[:2],
                max_length
            )
            if option3:
                title_options.append({
                    'title': option3,
                    'length': len(option3),
                    'remaining_chars': max_length - len(option3),
                    'keywords_included': target_keywords[:2],
                    'strategy': 'brand_plus_multiple',
                    'pros': ['Multiple keyword targets', 'Better discoverability'],
                    'cons': ['May feel cluttered', 'Less brand focus']
                })

        # Option 4: Keyword-first approach (for new apps)
        if target_keywords and not include_brand:
            option4 = " ".join(target_keywords[:2])[:max_length]
            title_options.append({
                'title': option4,
                'length': len(option4),
                'remaining_chars': max_length - len(option4),
                'keywords_included': target_keywords[:2],
                'strategy': 'keyword_first',
                'pros': ['Maximum SEO benefit', 'Clear functionality'],
                'cons': ['No brand recognition', 'Generic appearance']
            })

        return {
            'platform': self.platform,
            'max_length': max_length,
            'options': title_options,
            'recommendation': self._recommend_title_option(title_options)
        }

    def optimize_description(
        self,
        app_info: Dict[str, Any],
        target_keywords: List[str],
        description_type: str = 'full'
    ) -> Dict[str, Any]:
        """
        Optimize app description with keyword integration and conversion focus.

        Args:
            app_info: Dict with 'name', 'key_features', 'unique_value', 'target_audience'
            target_keywords: List of keywords to integrate naturally
            description_type: 'full', 'short' (Google), 'subtitle' (Apple)

        Returns:
            Optimized description with analysis
        """
        if description_type == 'short' and self.platform == 'google':
            return self._optimize_short_description(app_info, target_keywords)
        elif description_type == 'subtitle' and self.platform == 'apple':
            return self._optimize_subtitle(app_info, target_keywords)
        else:
            return self._optimize_full_description(app_info, target_keywords)

    def optimize_keyword_field(
        self,
        target_keywords: List[str],
        app_title: str = "",
        app_description: str = ""
    ) -> Dict[str, Any]:
        """
        Optimize Apple's 100-character keyword field.

        Rules:
        - No spaces between commas
        - No plural forms if singular exists
        - No duplicates
        - Keywords in title/subtitle are already indexed

        Args:
            target_keywords: List of target keywords
            app_title: Current app title (to avoid duplication)
            app_description: Current description (to check coverage)

        Returns:
            Optimized keyword field (comma-separated, no spaces)
        """
        if self.platform != 'apple':
            return {'error': 'Keyword field optimization only applies to Apple App Store'}

        max_length = self.limits['keywords']

        # Extract words already in title (these don't need to be in keyword field)
        title_words = set(app_title.lower().split()) if app_title else set()

        # Process keywords
        processed_keywords = []
        for keyword in target_keywords:
            keyword_lower = keyword.lower().strip()

            # Skip if already in title
            if keyword_lower in title_words:
                continue

            # Remove duplicates and process
            words = keyword_lower.split()
            for word in words:
                if word not in processed_keywords and word not in title_words:
                    processed_keywords.append(word)

        # Remove plurals if singular exists
        deduplicated = self._remove_plural_duplicates(processed_keywords)

        # Build keyword field within 100 character limit
        keyword_field = self._build_keyword_field(deduplicated, max_length)

        # Calculate keyword density in description
        density = self._calculate_coverage(target_keywords, app_description)

        return {
            'keyword_field': keyword_field,
            'length': len(keyword_field),
            'remaining_chars': max_length - len(keyword_field),
            'keywords_included': keyword_field.split(','),
            'keywords_count': len(keyword_field.split(',')),
            'keywords_excluded': [kw for kw in target_keywords if kw.lower() not in keyword_field],
            'description_coverage': density,
            'optimization_tips': [
                'Keywords in title are auto-indexed - no need to repeat',
                'Use singular forms only (Apple indexes plurals automatically)',
                'No spaces between commas to maximize character usage',
                'Update keyword field with each app update to test variations'
            ]
        }

    def validate_character_limits(
        self,
        metadata: Dict[str, str]
    ) -> Dict[str, Any]:
        """
        Validate all metadata fields against platform character limits.

        Args:
            metadata: Dictionary of field_name: value

        Returns:
            Validation report with errors and warnings
        """
        validation_results = {
            'is_valid': True,
            'errors': [],
            'warnings': [],
            'field_status': {}
        }

        for field_name, value in metadata.items():
            if field_name not in self.limits:
                validation_results['warnings'].append(
                    f"Unknown field '{field_name}' for {self.platform} platform"
                )
                continue

            max_length = self.limits[field_name]
            actual_length = len(value)
            remaining = max_length - actual_length

            field_status = {
                'value': value,
                'length': actual_length,
                'limit': max_length,
                'remaining': remaining,
                'is_valid': actual_length <= max_length,
                'usage_percentage': round((actual_length / max_length) * 100, 1)
            }

            validation_results['field_status'][field_name] = field_status

            if actual_length > max_length:
                validation_results['is_valid'] = False
                validation_results['errors'].append(
                    f"'{field_name}' exceeds limit: {actual_length}/{max_length} chars"
                )
            elif remaining > max_length * 0.2:  # More than 20% unused
                validation_results['warnings'].append(
                    f"'{field_name}' under-utilizes space: {remaining} chars remaining"
                )

        return validation_results

    def calculate_keyword_density(
        self,
        text: str,
        target_keywords: List[str]
    ) -> Dict[str, Any]:
        """
        Calculate keyword density in text.

        Args:
            text: Text to analyze
            target_keywords: Keywords to check

        Returns:
            Density analysis
        """
        text_lower = text.lower()
        total_words = len(text_lower.split())

        keyword_densities = {}
        for keyword in target_keywords:
            keyword_lower = keyword.lower()
            count = text_lower.count(keyword_lower)
            density = (count / total_words * 100) if total_words > 0 else 0

            keyword_densities[keyword] = {
                'occurrences': count,
                'density_percentage': round(density, 2),
                'status': self._assess_density(density)
            }

        # Overall assessment
        total_keyword_occurrences = sum(kw['occurrences'] for kw in keyword_densities.values())
        overall_density = (total_keyword_occurrences / total_words * 100) if total_words > 0 else 0

        return {
            'total_words': total_words,
            'keyword_densities': keyword_densities,
            'overall_keyword_density': round(overall_density, 2),
            'assessment': self._assess_overall_density(overall_density),
            'recommendations': self._generate_density_recommendations(keyword_densities)
        }

    def _build_title_with_keywords(
        self,
        app_name: str,
        keywords: List[str],
        max_length: int
    ) -> Optional[str]:
        """Build title combining app name and keywords within limit."""
        separators = [' - ', ': ', ' | ']

        for sep in separators:
            for kw in keywords:
                title = f"{app_name}{sep}{kw}"
                if len(title) <= max_length:
                    return title

        return None

    def _optimize_short_description(
        self,
        app_info: Dict[str, Any],
        target_keywords: List[str]
    ) -> Dict[str, Any]:
        """Optimize Google Play short description (80 chars)."""
        max_length = self.limits['short_description']

        # Focus on unique value proposition with primary keyword
        unique_value = app_info.get('unique_value', '')
        primary_keyword = target_keywords[0] if target_keywords else ''

        # Template: [Primary Keyword] - [Unique Value]
        short_desc = f"{primary_keyword.title()} - {unique_value}"[:max_length]

        return {
            'short_description': short_desc,
            'length': len(short_desc),
            'remaining_chars': max_length - len(short_desc),
            'keywords_included': [primary_keyword] if primary_keyword in short_desc.lower() else [],
            'strategy': 'keyword_value_proposition'
        }

    def _optimize_subtitle(
        self,
        app_info: Dict[str, Any],
        target_keywords: List[str]
    ) -> Dict[str, Any]:
        """Optimize Apple App Store subtitle (30 chars)."""
        max_length = self.limits['subtitle']

        # Very concise - primary keyword or key feature
        primary_keyword = target_keywords[0] if target_keywords else ''
        key_feature = app_info.get('key_features', [''])[0] if app_info.get('key_features') else ''

        options = [
            primary_keyword[:max_length],
            key_feature[:max_length],
            f"{primary_keyword} App"[:max_length]
        ]

        return {
            'subtitle_options': [opt for opt in options if opt],
            'max_length': max_length,
            'recommendation': options[0] if options else ''
        }

    def _optimize_full_description(
        self,
        app_info: Dict[str, Any],
        target_keywords: List[str]
    ) -> Dict[str, Any]:
        """Optimize full app description (4000 chars for both platforms)."""
        max_length = self.limits.get('description', self.limits.get('full_description', 4000))

        # Structure: Hook → Features → Benefits → Social Proof → CTA
        sections = []

        # Hook (with primary keyword)
        primary_keyword = target_keywords[0] if target_keywords else ''
        unique_value = app_info.get('unique_value', '')
        hook = f"{unique_value} {primary_keyword.title()} that helps you achieve more.\n\n"
        sections.append(hook)

        # Features (with keywords naturally integrated)
        features = app_info.get('key_features', [])
        if features:
            sections.append("KEY FEATURES:\n")
            for i, feature in enumerate(features[:5], 1):
                # Integrate keywords naturally
                feature_text = f"• {feature}"
                if i <= len(target_keywords):
                    keyword = target_keywords[i-1]
                    if keyword.lower() not in feature.lower():
                        feature_text = f"• {feature} with {keyword}"
                sections.append(f"{feature_text}\n")
            sections.append("\n")

        # Benefits
        target_audience = app_info.get('target_audience', 'users')
        sections.append(f"PERFECT FOR:\n{target_audience}\n\n")

        # Social proof placeholder
        sections.append("WHY USERS LOVE US:\n")
        sections.append("Join thousands of satisfied users who have transformed their workflow.\n\n")

        # CTA
        sections.append("Download now and start experiencing the difference!")

        # Combine and validate length
        full_description = "".join(sections)
        if len(full_description) > max_length:
            full_description = full_description[:max_length-3] + "..."

        # Calculate keyword density
        density = self.calculate_keyword_density(full_description, target_keywords)

        return {
            'full_description': full_description,
            'length': len(full_description),
            'remaining_chars': max_length - len(full_description),
            'keyword_analysis': density,
            'structure': {
                'has_hook': True,
                'has_features': len(features) > 0,
                'has_benefits': True,
                'has_cta': True
            }
        }

    def _remove_plural_duplicates(self, keywords: List[str]) -> List[str]:
        """Remove plural forms if singular exists."""
        deduplicated = []
        singular_set = set()

        present = set(keywords)
        for keyword in keywords:
            # Only fold a plural into its singular when that singular is also listed
            # ("focus" or "news" must not become "focu" / "new").
            if keyword.endswith('s') and len(keyword) > 1 and keyword[:-1] in present:
                keyword = keyword[:-1]
            if keyword not in singular_set:
                deduplicated.append(keyword)
                singular_set.add(keyword)

        return deduplicated

    def _build_keyword_field(self, keywords: List[str], max_length: int) -> str:
        """Build comma-separated keyword field within character limit."""
        keyword_field = ""

        for keyword in keywords:
            test_field = f"{keyword_field},{keyword}" if keyword_field else keyword
            if len(test_field) <= max_length:
                keyword_field = test_field
            else:
                break

        return keyword_field

    def _calculate_coverage(self, keywords: List[str], text: str) -> Dict[str, int]:
        """Calculate how many keywords are covered in text."""
        text_lower = text.lower()
        coverage = {}

        for keyword in keywords:
            coverage[keyword] = text_lower.count(keyword.lower())

        return coverage

    def _assess_density(self, density: float) -> str:
        """Assess individual keyword density."""
        if density < 0.5:
            return "too_low"
        elif density <= 2.5:
            return "optimal"
        else:
            return "too_high"

    def _assess_overall_density(self, density: float) -> str:
        """Assess overall keyword density."""
        if density < 2:
            return "Under-optimized: Consider adding more keyword variations"
        elif density <= 5:
            return "Optimal: Good keyword integration without stuffing"
        elif density <= 8:
            return "High: Approaching keyword stuffing - reduce keyword usage"
        else:
            return "Too High: Keyword stuffing detected - rewrite for natural flow"

    def _generate_density_recommendations(
        self,
        keyword_densities: Dict[str, Dict[str, Any]]
    ) -> List[str]:
        """Generate recommendations based on keyword density analysis."""
        recommendations = []

        for keyword, data in keyword_densities.items():
            if data['status'] == 'too_low':
                recommendations.append(
                    f"Increase usage of '{keyword}' - currently only {data['occurrences']} times"
                )
            elif data['status'] == 'too_high':
                recommendations.append(
                    f"Reduce usage of '{keyword}' - appears {data['occurrences']} times (keyword stuffing risk)"
                )

        if not recommendations:
            recommendations.append("Keyword density is well-balanced")

        return recommendations

    def _recommend_title_option(self, options: List[Dict[str, Any]]) -> str:
        """Recommend best title option based on strategy."""
        if not options:
            return "No valid options available"

        # Prefer brand_plus_primary for established apps
        for option in options:
            if option['strategy'] == 'brand_plus_primary':
                return f"Recommended: '{option['title']}' (Balance of brand and SEO)"

        # Fallback to first option
        return f"Recommended: '{options[0]['title']}' ({options[0]['strategy']})"


def optimize_app_metadata(
    platform: str,
    app_info: Dict[str, Any],
    target_keywords: List[str]
) -> Dict[str, Any]:
    """
    Convenience function to optimize all metadata fields.

    Args:
        platform: 'apple' or 'google'
        app_info: App information dictionary
        target_keywords: Target keywords list

    Returns:
        Complete metadata optimization package
    """
    optimizer = MetadataOptimizer(platform)

    return {
        'platform': platform,
        'title': optimizer.optimize_title(
            app_info['name'],
            target_keywords
        ),
        'description': optimizer.optimize_description(
            app_info,
            target_keywords,
            'full'
        ),
        'keyword_field': optimizer.optimize_keyword_field(
            target_keywords
        ) if platform == 'apple' else None
    }


# --------------------------------------------------------------------------- command line

PLATFORM_ALIASES = {'apple': 'apple', 'ios': 'apple', 'app_store': 'apple',
                    'google': 'google', 'android': 'google', 'google_play': 'google'}


def _words(text: str) -> List[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _covered(word: str, indexed: set) -> bool:
    """A word counts as indexed when it, its plural or its singular is present."""
    return word in indexed or word + 's' in indexed or (word.endswith('s') and word[:-1] in indexed)


def main() -> int:
    from aso_cli import (InputError, base_parser, build_report, clip, emit, finding, load_input,
                         require_object, trim_to_limit)

    parser = base_parser(
        "Check a store listing against character limits, keyword-field rules and target keywords.",
        "listing JSON: {platform, metadata: {title, subtitle, keywords, description, ...}, target_keywords}",
    )
    args = parser.parse_args()
    data = require_object(load_input(args.input), 'listing')
    platform = PLATFORM_ALIASES.get(str(data.get('platform', '')).strip().lower())
    if not platform:
        raise InputError(f"platform must be apple/ios or google/android, got {data.get('platform')!r}")
    metadata = data.get('metadata')
    if not isinstance(metadata, dict) or not metadata:
        raise InputError("'metadata' must be a non-empty object of field: text")
    targets = data.get('target_keywords', [])
    if not isinstance(targets, list) or not all(isinstance(t, str) for t in targets):
        raise InputError("'target_keywords' must be a list of strings")
    targets = [t.strip() for t in targets if t.strip()]

    optimizer = MetadataOptimizer(platform)
    not_read: List[str] = []
    fields: Dict[str, str] = {}
    for name, value in metadata.items():
        key = 'full_description' if platform == 'google' and name == 'description' else name
        if not isinstance(value, str):
            not_read.append(f"metadata.{name}: expected text, got {type(value).__name__}")
        elif key not in optimizer.limits:
            not_read.append(f"metadata.{name}: not a {platform} field ({', '.join(optimizer.limits)})")
        else:
            fields[key] = value
    if not fields:
        raise InputError(f"no readable {platform} metadata field in {args.input}")

    findings: List[Dict[str, Any]] = []
    validation = optimizer.validate_character_limits(fields)
    for name, st in validation['field_status'].items():
        if not st['is_valid']:
            if name == 'keywords':
                continue  # rebuilt below with the keyword-field rules
            trimmed = trim_to_limit(st['value'], st['limit'])
            brand = data.get('app_name')
            if name == 'title' and isinstance(brand, str) and brand.strip() and targets:
                options = optimizer.optimize_title(brand.strip(), targets)['options']
                keyed = [o for o in options if o['keywords_included']]
                if keyed:
                    trimmed = keyed[0]['title']
            findings.append(finding(
                'over-limit', f"metadata.{name}", f"{st['length']} chars: \"{clip(st['value'], 90)}\"",
                f"{platform} limit for {name} is {st['limit']} characters",
                f"Replace {name} with \"{clip(trimmed, 160)}\" ({len(trimmed)} chars), or rewrite it under {st['limit']}.",
                impact=5))

    result: Dict[str, Any] = {'platform': platform, 'limits': optimizer.limits,
                              'field_usage': {n: f"{st['length']}/{st['limit']}"
                                              for n, st in validation['field_status'].items()}}

    # Apple keyword field: no spaces, no words already in title/subtitle, no duplicates or plurals
    if platform == 'apple' and 'keywords' in fields:
        field = fields['keywords']
        entries = [e.strip() for e in field.split(',') if e.strip()]
        indexed = set(_words(fields.get('title', '') + ' ' + fields.get('subtitle', '')))
        problems = []
        if ', ' in field or ' ,' in field:
            problems.append('spaces around commas')
        in_title = [e for e in entries if all(_covered(w, indexed) for w in _words(e))]
        if in_title:
            problems.append('repeats title/subtitle words: ' + ', '.join(in_title))
        lowered = [e.lower() for e in entries]
        dupes = sorted({e for e in lowered if lowered.count(e) > 1})
        if dupes:
            problems.append('duplicates: ' + ', '.join(dupes))
        plurals = [e for e in lowered if e.endswith('s') and e[:-1] in lowered]
        if plurals:
            problems.append('plural of a listed singular: ' + ', '.join(plurals))
        if len(field) > optimizer.limits['keywords']:
            problems.append(f"{len(field)}/{optimizer.limits['keywords']} chars")
        optimized = optimizer.optimize_keyword_field(
            entries + targets, fields.get('title', '') + ' ' + fields.get('subtitle', ''),
            fields.get('description', ''))
        result['keyword_field'] = {'current': field, 'suggested': optimized['keyword_field'],
                                   'suggested_length': optimized['length']}
        if problems:
            findings.append(finding(
                'keyword-field-waste', 'metadata.keywords', f"\"{field}\" ({'; '.join(problems)})",
                'Apple keyword field: 100 chars, comma-separated without spaces; title/subtitle words '
                'are already indexed; singular covers plural',
                f"Replace the keyword field with \"{optimized['keyword_field']}\" ({optimized['length']}/100 chars).",
                impact=4))

    # Target keywords must be indexed somewhere
    if targets:
        if platform == 'apple':
            indexed_text = ' '.join(fields.get(f, '') for f in ('title', 'subtitle', 'keywords'))
            where = 'title, subtitle or keyword field'
        else:
            indexed_text = ' '.join(fields.get(f, '') for f in ('title', 'short_description', 'full_description'))
            where = 'title, short description or full description'
        indexed_words = set(_words(indexed_text.replace(',', ' ')))
        missing = [t for t in targets if not all(_covered(w, indexed_words) for w in _words(t))]
        result['target_keywords'] = {'indexed': [t for t in targets if t not in missing], 'missing': missing}
        for t in missing:
            if platform == 'apple':
                add = [w for w in _words(t) if not _covered(w, indexed_words)]
                suggested = set(result.get('keyword_field', {}).get('suggested', '').split(','))
                fix = f"Add '{','.join(add)}' to the keyword field" + (
                    " (already in the suggested keyword field below)." if add and all(w in suggested for w in add)
                    else f" ({100 - len(fields.get('keywords', ''))} of 100 chars free now).")
            else:
                fix = f"Work '{t}' into the short description (80 chars) or the first lines of the full description."
            findings.append(finding('target-not-indexed', f"target keyword '{t}'", t,
                                    f"every target keyword should appear in the {where}", fix, impact=3))

        desc_field = 'description' if platform == 'apple' else 'full_description'
        if desc_field in fields and fields[desc_field].strip():
            density = optimizer.calculate_keyword_density(fields[desc_field], targets)
            result['description_density'] = density
            words = density['total_words']
            for kw, d in density['keyword_densities'].items():
                if d['status'] == 'too_high':
                    keep = max(1, int(words * 0.025))
                    findings.append(finding(
                        'keyword-stuffing', f"metadata.{desc_field}",
                        f"'{kw}' appears {d['occurrences']} times in {words} words ({d['density_percentage']}%)",
                        'per-keyword density above 2.5% reads as stuffing',
                        f"Cut '{kw}' to at most {keep} use{'s' if keep != 1 else ''} in the {desc_field}; "
                        f"replace the rest with the feature it describes.",
                        impact=2, heuristic=True))

    notes = [w for w in validation['warnings'] if 'under-utilizes' in w]
    result['notes'] = [n + ' (internal heuristic: more than 20% of the limit unused)' for n in notes]

    app_name = data.get('app_name')
    if isinstance(app_name, str) and app_name.strip() and targets:
        seen_titles = set()
        result['title_options'] = []
        for o in optimizer.optimize_title(app_name.strip(), targets)['options']:
            if o['title'] not in seen_titles:
                seen_titles.add(o['title'])
                result['title_options'].append(
                    {'title': o['title'], 'length': o['length'], 'strategy': o['strategy']})

    report = build_report('metadata_optimizer', args.input,
                          {'platform': platform, 'fields': len(fields), 'target keywords': len(targets)},
                          not_read, findings, result)

    def render(r: Dict[str, Any]) -> List[str]:
        out = ['Field usage: ' + ', '.join(f"{k} {v}" for k, v in r['field_usage'].items())]
        if 'keyword_field' in r:
            out.append(f"Suggested keyword field (paste-ready, {r['keyword_field']['suggested_length']}/100):")
            out.append(f"  {r['keyword_field']['suggested']}")
        if 'target_keywords' in r:
            out.append('Target keywords indexed: ' + (', '.join(r['target_keywords']['indexed']) or 'none'))
        if r.get('title_options'):
            out.append('Title options:')
            out.extend(f"  - {o['title']} ({o['length']} chars, {o['strategy']})" for o in r['title_options'])
        if r['notes']:
            out.append('Notes:')
            out.extend(f"  - {n}" for n in r['notes'])
        return out

    return emit(report, args.format, render)


if __name__ == '__main__':
    from aso_cli import run
    run(main)
