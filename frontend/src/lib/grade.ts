// ---------------------------------------------------------------------------
// Grade ladder — one source for both the badge render and the popularScore
// sort key. Normalizes defensively: full-width → half-width (NFKC), uppercase,
// trim, then accept "G1"/"GI" (and the JRA roman Ⅰ/Ⅱ/Ⅲ that NFKC folds to
// I/II/III). Returns null for ungraded ("OP", "Listed", "") and for the dirt
// Jpn grades (JpnI/JpnII/JpnIII) — those are a different system and must not
// wear a turf-G badge.
//
// Casing: returns the CANONICAL "G1"/"G2"/"G3" form so it slots directly into
// the shared `.grade-chip grade-G1/G2/G3` CSS (same convention the roundup
// ReferenceScreen uses — single grade-chip system app-wide).
// ---------------------------------------------------------------------------
export function gradeClass(
  gradeLabel: string | null | undefined,
): "G1" | "G2" | "G3" | null {
  if (!gradeLabel) return null;
  const g = gradeLabel.normalize("NFKC").toUpperCase().trim();
  if (g === "G1" || g === "GI") return "G1";
  if (g === "G2" || g === "GII") return "G2";
  if (g === "G3" || g === "GIII") return "G3";
  return null;
}
