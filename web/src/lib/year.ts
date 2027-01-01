// The year in review, as written by build_year.py, and its sentences.
import { num, type Legend } from "./atlas";
import type { Kind, Series } from "./archive";
import { locale, tr, type Lang } from "./i18n";

export type Ranked = {
  t: number; t_anom: number; n: number; n_pct: number; n_norm: number;
  warm: number; cold: number; wet: number; dry: number; years: number; first: number;
};
export type Month = { month: number } & Partial<Ranked>;
type Who = { code: string; name: string; name_it: string; alt: number };
export type Top = { value: number; at: (Who & { date: string })[] } | null;
export type Count = { n: number | null; mean: number | null; record: boolean };
type DayValue = { date: string; value: number };
export type YearData = {
  year: number; period: [number, number];
  stations: { t: number; n: number };
  total: Ranked;
  years: { year: number; t_anom: number; n: number; n_pct: number }[];
  months: Month[];
  days: { dates: string[] } & Record<"tmin" | "tmax" | "tmean" | "tmean_anom" | "norm_tmin" | "norm_tmax" | "norm_tmean" | "lo" | "hi" | "n", Series>;
  cumulative: Record<string, [number, number][]>; // "norm" and every year: day of the year, mm so far
  above: number;
  ranks: { warm: number; cold: number; days: number };
  network: { warmest: DayValue; coldest: DayValue; wettest: DayValue; dry: { from: string; to: string; days: number } | null };
  extremes: Record<"tmax" | "tmin" | "night" | "n" | "gust" | "snow", Top>;
  sunniest: (Who & { value: number }) | null;
  kenntage: { towns: (Who & Record<Kind, Count>)[]; most: Partial<Record<Kind, (Who & Count)[]>> };
  maps: string[];
  legend: Record<"tanom" | "month" | "nsum", Legend>;
};

/** Newest first; empty without an archive checkout. */
export const years: YearData[] = Object.values(
  import.meta.glob<{ default: YearData }>("../data/years/*.json", { eager: true }),
).map((m) => m.default).sort((a, b) => b.year - a.year);

const fmt = (lang: Lang, o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat(locale(lang), { ...o, timeZone: "Europe/Rome" });
const at = (d: string) => new Date(`${d}T12:00:00Z`);
/** "27. Juni" */
export const dayMonth = (d: string, lang: Lang) => fmt(lang, { day: "numeric", month: "long" }).format(at(d));
export const monthName = (m: number, lang: Lang, style: "long" | "short" = "long") =>
  fmt(lang, { month: style }).format(new Date(Date.UTC(2026, m - 1, 15)));

const ORD: Record<Lang, string[]> = { de: ["", "zweit", "dritt"], it: ["", "secondo ", "terzo "] };
type Ends = [de: string, it: string];
/** "wärmste", "drittwärmste" / "più caldo", "terzo più caldo"; null in the middle of the field. */
function place(hi: number, lo: number, high: Ends, low: Ends, lang: Lang) {
  const [rank, word] = hi <= lo ? [hi, high] : [lo, low];
  return rank > 3 ? null : ORD[lang][rank - 1] + tr(lang, ...word);
}
const WARM: Ends = ["wärmste", "più caldo"], COLD: Ends = ["kälteste", "più freddo"];
const WET: Ends = ["nasseste", "più piovoso"], DRY: Ends = ["trockenste", "più asciutto"];
export const warmth = (r: Ranked, lang: Lang) => place(r.warm, r.cold, WARM, COLD, lang);
export const wetness = (r: Ranked, lang: Lang) => place(r.wet, r.dry, WET, DRY, lang);

/** Two sentences on temperature and precipitation of the year. */
export function yearLede(y: YearData, lang: Lang): string {
  const r = y.total, a = num(Math.abs(r.t_anom), 1, lang), p = y.period.join("–");
  const w = warmth(r, lang), n = wetness(r, lang);
  const temp = tr(lang,
    (w ? `${y.year} war in Südtirol das ${w} Jahr seit ${r.first}` : `${y.year} lag in Südtirol bei der Temperatur auf Rang ${r.warm} von ${r.years} Jahren seit ${r.first}`) +
      (Math.abs(r.t_anom) < 0.05 ? ` und so warm wie das Mittel ${p}.` : ` und ${a} Grad ${r.t_anom > 0 ? "wärmer" : "kälter"} als das Mittel ${p}.`),
    (w ? `Il ${y.year} è stato in Alto Adige l’anno ${w} dal ${r.first}` : `Il ${y.year} è stato in Alto Adige al ${r.warm}° posto per temperatura su ${r.years} anni dal ${r.first}`) +
      (Math.abs(r.t_anom) < 0.05 ? ` e in linea con la media ${p}.` : ` e ${a} gradi più ${r.t_anom > 0 ? "caldo" : "freddo"} della media ${p}.`));
  const rain = tr(lang,
    `Mit ${num(r.n, 0)} Millimetern fielen ${num(r.n_pct, 0)} Prozent des üblichen Niederschlags` + (n ? `; es war das ${n} Jahr der Reihe.` : "."),
    `Con ${num(r.n, 0, lang)} millimetri è caduto il ${num(r.n_pct, 0, lang)} per cento delle precipitazioni consuete` + (n ? `: l’anno ${n} della serie.` : "."));
  return `${temp} ${rain}`;
}

/** What stands out about a month: "wärmster April seit 2015, drittrockenster". */
export function monthNotes(m: Month, lang: Lang): string[] {
  if (m.t_anom == null) return [];
  const r = m as Ranked;
  const masc = (s: string | null) => s && (lang === "de" ? `${s}r` : s);
  return [masc(warmth(r, lang)), masc(wetness(r, lang))].filter((s): s is string => !!s);
}
