import type { ImageQuality } from '../types';

export class ImageDecodeError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'ImageDecodeError';
  }
}

export function loadImageElement(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.decoding = 'async';
    image.onload = () => {
      if (image.naturalWidth > 0 && image.naturalHeight > 0) {
        resolve(image);
      } else {
        reject(new ImageDecodeError('The image has no readable size.'));
      }
    };
    image.onerror = () => reject(new ImageDecodeError('The image could not be opened.'));
    image.src = src;
  });
}

/**
 * On-device clarity check. This is a simple brightness and edge-energy heuristic.
 * It does not identify objects or read text. It only catches obviously poor photos.
 */
export async function measureImageQuality(src: string): Promise<ImageQuality> {
  const image = await loadImageElement(src);
  const naturalWidth = image.naturalWidth;
  const naturalHeight = image.naturalHeight;
  const maxSide = 320;
  const scale = Math.min(1, maxSide / Math.max(naturalWidth, naturalHeight));
  const width = Math.max(1, Math.round(naturalWidth * scale));
  const height = Math.max(1, Math.round(naturalHeight * scale));

  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) {
    throw new ImageDecodeError('This browser cannot inspect image pixels.');
  }

  context.drawImage(image, 0, 0, width, height);
  let pixels: Uint8ClampedArray;
  try {
    pixels = context.getImageData(0, 0, width, height).data;
  } catch {
    throw new ImageDecodeError('The image pixels could not be read.');
  }

  const gray = new Float32Array(width * height);
  let sum = 0;
  let sumSquares = 0;
  for (let index = 0; index < gray.length; index += 1) {
    const offset = index * 4;
    const luminance = 0.2126 * pixels[offset] + 0.7152 * pixels[offset + 1] + 0.0722 * pixels[offset + 2];
    gray[index] = luminance;
    sum += luminance;
    sumSquares += luminance * luminance;
  }

  const count = gray.length;
  const mean = sum / count;
  const variance = Math.max(0, sumSquares / count - mean * mean);
  const contrast = Math.sqrt(variance);

  let lapSum = 0;
  let lapSquares = 0;
  let lapCount = 0;
  for (let y = 1; y < height - 1; y += 1) {
    for (let x = 1; x < width - 1; x += 1) {
      const index = y * width + x;
      const laplacian = 4 * gray[index] - gray[index - 1] - gray[index + 1] - gray[index - width] - gray[index + width];
      lapSum += laplacian;
      lapSquares += laplacian * laplacian;
      lapCount += 1;
    }
  }
  const lapMean = lapCount > 0 ? lapSum / lapCount : 0;
  const lapVariance = lapCount > 0 ? Math.max(0, lapSquares / lapCount - lapMean * lapMean) : 0;

  const issues: string[] = [];
  let level: ImageQuality['level'] = 'good';

  if (naturalWidth < 64 || naturalHeight < 64) {
    level = 'small';
    issues.push('The image is very small');
  } else if (mean < 42) {
    level = 'dark';
    issues.push('The image is too dark');
  } else if (mean > 228 && contrast < 22) {
    level = 'bright';
    issues.push('The image is too bright or washed out');
  } else if (lapVariance < 55) {
    level = 'blurry';
    issues.push('The image looks soft or blurry');
  }

  let label = 'Image clarity looks usable';
  if (level === 'small') label = 'Image is too small to check well';
  if (level === 'dark') label = 'Image is too dark';
  if (level === 'bright') label = 'Image is too bright or washed out';
  if (level === 'blurry') label = 'Image looks soft or blurry';

  return {
    width: naturalWidth,
    height: naturalHeight,
    brightness: Math.round(mean),
    contrast: Math.round(contrast),
    sharpness: Math.round(Math.min(100, (lapVariance / 600) * 100)),
    level,
    label,
    issues,
  };
}
