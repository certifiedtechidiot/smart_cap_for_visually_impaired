export type Severity = 'critical' | 'caution' | 'info';

export interface SafetyAnalysis {
  title: string;
  critical: {
    level: Severity;
    heading: string;
    detail: string;
  };
  summary: string;
  nextStep: string;
  spokenText: string;
  sourceLabel: string;
  notice?: string;
}

export interface ImageQuality {
  width: number;
  height: number;
  brightness: number;
  contrast: number;
  sharpness: number;
  level: 'good' | 'dark' | 'bright' | 'blurry' | 'small';
  label: string;
  issues: string[];
}
