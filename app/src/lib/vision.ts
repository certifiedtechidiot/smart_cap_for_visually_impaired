import type { ImageQuality, SafetyAnalysis, Severity } from '../types';
import { ImageDecodeError, measureImageQuality } from './imageQuality';

const MAX_FILE_BYTES = 20 * 1024 * 1024;
const REMOTE_TIMEOUT_MS = 20_000;

export class VisionError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'VisionError';
  }
}

export interface VisionRequest {
  imageBase64: string;
  mimeType: string;
}

export interface VisionProvider {
  readonly id: string;
  readonly label: string;
  analyze(request: VisionRequest, signal: AbortSignal): Promise<SafetyAnalysis>;
}

export interface VisionOutcome {
  analysis: SafetyAnalysis;
  quality: ImageQuality;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function readText(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function isSeverity(value: unknown): value is Severity {
  return value === 'critical' || value === 'caution' || value === 'info';
}

function parseRemoteAnalysis(raw: unknown): SafetyAnalysis | null {
  if (!isRecord(raw)) return null;
  const candidate = isRecord(raw.analysis) ? raw.analysis : raw;
  if (!isRecord(candidate.critical)) return null;
  const critical = candidate.critical;
  const level = critical.level;
  const heading = readText(critical.heading);
  const detail = readText(critical.detail);
  const summary = readText(candidate.summary);
  const nextStep = readText(candidate.nextStep);
  if (!isSeverity(level) || !heading || !detail || !summary || !nextStep) return null;
  const title = readText(candidate.title) || 'Photo reading';
  const spokenText =
    readText(candidate.spokenText) ||
    `Safety first. ${heading}. ${detail} Summary. ${summary} Next step. ${nextStep}`;
  return {
    title,
    critical: { level, heading, detail },
    summary,
    nextStep,
    spokenText,
    sourceLabel: 'AI vision service',
  };
}

function explainRemoteFailure(error: unknown): string {
  if (error instanceof VisionError) return error.message;
  if (error instanceof Error && error.name === 'AbortError') return 'the request timed out';
  return 'the service could not be reached';
}

/**
 * Optional real vision hook. Set VITE_VISION_ENDPOINT to use it.
 * Request JSON: { imageBase64, mimeType }. Response JSON: SafetyAnalysis, or { analysis: SafetyAnalysis }.
 */
class RemoteVisionProvider implements VisionProvider {
  readonly id = 'remote-vision';
  readonly label = 'AI vision service';

  constructor(
    private readonly endpoint: string,
    private readonly apiKey: string,
  ) {}

  async analyze(request: VisionRequest, signal: AbortSignal): Promise<SafetyAnalysis> {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (this.apiKey) headers.Authorization = `Bearer ${this.apiKey}`;

    let response: Response;
    try {
      response = await fetch(this.endpoint, {
        method: 'POST',
        headers,
        body: JSON.stringify(request),
        signal,
      });
    } catch (error) {
      if (error instanceof Error && error.name === 'AbortError') throw new VisionError('the request timed out');
      throw new VisionError('the network request failed');
    }

    if (!response.ok) {
      if (response.status === 429) throw new VisionError('the rate limit was reached');
      if (response.status === 401 || response.status === 403) throw new VisionError('access was refused');
      if (response.status >= 500) throw new VisionError('the service had a server error');
      throw new VisionError(`the service answered with status ${response.status}`);
    }

    let raw: unknown;
    try {
      raw = await response.json();
    } catch {
      throw new VisionError('the reply was not valid JSON');
    }

    const analysis = parseRemoteAnalysis(raw);
    if (!analysis) throw new VisionError('the reply was not in the expected format');
    return analysis;
  }
}

export function getRemoteVisionProvider(): VisionProvider | null {
  const endpoint = (import.meta.env.VITE_VISION_ENDPOINT ?? '').trim();
  if (!endpoint) return null;
  const apiKey = (import.meta.env.VITE_VISION_API_KEY ?? '').trim();
  return new RemoteVisionProvider(endpoint, apiKey);
}

function validateImageFile(file: File): void {
  if (!file || file.size === 0) {
    throw new VisionError('This file is empty. Choose a photo file, or pick one of the built-in samples below.');
  }
  if (!file.type.startsWith('image/')) {
    throw new VisionError('This is not an image file. Choose a JPG, PNG, WebP, or another photo format.');
  }
  if (file.size > MAX_FILE_BYTES) {
    throw new VisionError('This image is larger than 20 MB. Choose a smaller photo.');
  }
}

function fileToDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string' && reader.result.includes(',')) {
        resolve(reader.result);
      } else {
        reject(new VisionError('The image could not be read. It may be damaged.'));
      }
    };
    reader.onerror = () => reject(new VisionError('The image could not be read. It may be damaged.'));
    reader.readAsDataURL(file);
  });
}

function buildSpokenText(heading: string, detail: string, summary: string, nextStep: string): string {
  return `Safety first. ${heading}. ${detail} Summary. ${summary} Next step. ${nextStep}`;
}

function buildLocalFallback(quality: ImageQuality, notice?: string): SafetyAnalysis {
  if (quality.level !== 'good') {
    const firstIssue = quality.issues[0] ?? 'The image is not clear';
    const heading = `${firstIssue} — do not rely on this photo.`;
    const problemList = quality.issues.map((issue) => issue.toLowerCase()).join('; ');
    const detail = `The on-device check found: ${problemList}. No scene reading service is connected, so nothing in this photo has been identified.`;
    const summary =
      'Your photo loaded, but the image quality is too poor to check safely. LumaGuide cannot tell what text or objects are in it.';
    const nextStep =
      'Move to a brighter place and hold the phone steady. Take a new photo, or pick a built-in sample. Do not use this result for a safety decision.';
    return {
      title: 'Photo quality check',
      critical: { level: 'caution', heading, detail },
      summary,
      nextStep,
      spokenText: buildSpokenText(heading, detail, summary, nextStep),
      sourceLabel: 'On-device quality check',
      notice,
    };
  }

  const heading = 'Photo received — no scene reading in this offline demo';
  const detail =
    'Your photo loaded and the image clarity looks usable. No AI vision service is connected, so the app cannot read text or find obstacles in this photo.';
  const summary =
    'Your photo is ready, but LumaGuide has not read the scene. This demo works without an API key, so only the image clarity was checked.';
  const nextStep =
    'Pick a built-in sample for a full safety reading, or connect an optional vision service. Do not use this photo result for a safety decision.';
  return {
    title: 'Photo check',
    critical: { level: 'caution', heading, detail },
    summary,
    nextStep,
    spokenText: buildSpokenText(heading, detail, summary, nextStep),
    sourceLabel: 'On-device quality check',
    notice,
  };
}

export async function analyzeImageFile(file: File): Promise<VisionOutcome> {
  validateImageFile(file);
  const dataUrl = await fileToDataUrl(file);

  let quality: ImageQuality;
  try {
    quality = await measureImageQuality(dataUrl);
  } catch (error) {
    if (error instanceof ImageDecodeError) {
      throw new VisionError('This image could not be opened. It may be damaged or in a format this browser does not support.');
    }
    throw new VisionError('This image could not be checked in the browser. Try a different photo.');
  }

  const provider = getRemoteVisionProvider();
  if (provider) {
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), REMOTE_TIMEOUT_MS);
    try {
      const [prefix, base64] = dataUrl.split(',', 2);
      const mimeType = prefix.slice(prefix.indexOf(':') + 1).replace(';base64', '') || file.type;
      const analysis = await provider.analyze({ imageBase64: base64 ?? '', mimeType }, controller.signal);
      return { analysis, quality };
    } catch (error) {
      const notice = `The AI vision service did not answer: ${explainRemoteFailure(error)}. Showing an on-device clarity check instead.`;
      return { analysis: buildLocalFallback(quality, notice), quality };
    } finally {
      window.clearTimeout(timeoutId);
    }
  }

  return { analysis: buildLocalFallback(quality), quality };
}
