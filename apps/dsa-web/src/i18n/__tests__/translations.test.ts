import ts from 'typescript';
import { describe, expect, it } from 'vitest';
import { UI_TEXT } from '../uiText';
import { setInlineLanguage, tl } from '../inline';

const TURKISH = /[ıİğĞşŞçÇöÖüÜ]/;

// Same word in both languages, or a name.
const SAME_IN_BOTH = [
  'decisionSignals.market.hk', 'decisionSignals.portfolioEmpty', 'decisionSignals.riskSummary',
  'home.marketRegionHk', 'language.english', 'language.short.en', 'language.short.tr', 'language.short.zh', 'language.turkish',
  'layout.nav.backtest', 'layout.route.backtest.title',
  'runFlow.durationMs', 'runFlow.nodeKind.model', 'runFlow.summary.model',
  'stockTrend.model', 'usage.callType.unknown', 'usage.table.model',
];

// These files pick the language from their own tables.
const OWN_TABLES = /\/(i18n|locales|__tests__)\/|\.test\.|systemConfigI18n|marketPhase|reportLanguage|decisionAction|types\/analysis|MarketReviewReportView|AnalysisContextSummary|MarketStructureCard|ReportDiagnostics/;
// Not shown to the user: labels matched against data, or shown only in Turkish mode.
const NOT_UI = new Set(['Çağır', 'Piyasa aşaması: ', ' yapılandırma yardımı']);

const sources = import.meta.glob('../../**/*.{ts,tsx}', { query: '?raw', import: 'default', eager: true }) as Record<string, string>;

function turkishOutsideTl(path: string, code: string): string[] {
  const found: string[] = [];
  const file = ts.createSourceFile(path, code, ts.ScriptTarget.Latest, true, path.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const visit = (node: ts.Node) => {
    if (ts.isCallExpression(node) && node.expression.getText() === 'tl') return;
    if (ts.isPropertyAssignment(node) && node.name.getText() === 'keywords') return;
    const isText = ts.isJsxText(node) || ts.isStringLiteralLike(node) || ts.isTemplateHead(node) || ts.isTemplateMiddle(node) || ts.isTemplateTail(node);
    if (isText && TURKISH.test(node.text) && !NOT_UI.has(node.text)) {
      found.push(`${path}:${file.getLineAndCharacterOfPosition(node.getStart()).line + 1} ${node.text.trim()}`);
    }
    ts.forEachChild(node, visit);
  };
  visit(file);
  return found;
}

describe('translations', () => {
  it('has a Turkish text for every dictionary key', () => {
    const missing = Object.keys(UI_TEXT.en).filter((key) => {
      const k = key as keyof typeof UI_TEXT.en;
      return UI_TEXT.tr[k] === UI_TEXT.en[k] && !SAME_IN_BOTH.includes(key);
    });
    expect(missing).toEqual([]);
  });

  it('has no Turkish text in the English dictionary', () => {
    const turkish = Object.entries(UI_TEXT.en).filter(([key, text]) => key !== 'language.turkish' && TURKISH.test(text));
    expect(turkish).toEqual([]);
  });

  it('gives every Turkish text in the code an English side', () => {
    const found = Object.entries(sources)
      .filter(([path]) => !OWN_TABLES.test(path.startsWith('../../') ? path.replace('../../', '/src/') : path.replace(/^\.+\//, '/i18n/')))
      .flatMap(([path, code]) => turkishOutsideTl(path, code));
    expect(found).toEqual([]);
  }, 30_000);

  it('has a Turkish side in every text table that has an English one', () => {
    const found: string[] = [];
    for (const [path, code] of Object.entries(sources)) {
      if (/__tests__|\.test\.|systemConfigI18n/.test(path)) continue;
      const visit = (node: ts.Node) => {
        if (ts.isObjectLiteralExpression(node)) {
          const names = node.properties.map((p) => p.name?.getText());
          if (names.includes('zh') && names.includes('en') && !names.includes('tr')) found.push(`${path}: ${node.parent.getText().slice(0, 40)}`);
        }
        ts.forEachChild(node, visit);
      };
      visit(ts.createSourceFile(path, code, ts.ScriptTarget.Latest, true, path.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS));
    }
    expect(found).toEqual([]);
  }, 30_000);

  it('switches inline texts with the UI language', () => {
    expect(tl('Kaydet', 'Save')).toBe('Kaydet');
    setInlineLanguage('en');
    expect(tl('Kaydet', 'Save')).toBe('Save');
  });
});
