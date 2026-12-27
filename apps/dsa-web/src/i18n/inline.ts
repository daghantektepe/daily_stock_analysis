import { getRuntimeInitialLanguage } from '../utils/uiLanguage';
import type { UiLanguage } from './uiText';

let current: UiLanguage = getRuntimeInitialLanguage();

export function setInlineLanguage(language: UiLanguage): void {
  current = language;
}

/** Picks the text for the active UI language: tl('Kaydet', 'Save'). */
export function tl(turkish: string, english: string): string {
  return current === 'en' ? english : turkish;
}
