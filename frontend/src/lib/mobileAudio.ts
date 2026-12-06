/**
 * Cross-platform browser audio capture (iOS Safari, Android Chrome, Desktop)
 * using MediaRecorder + Web Audio API 9-bar level metering + 16kHz 16-bit PCM WAV encoding.
 */

export const TARGET_SAMPLE_RATE = 16000;
export const IDLE_LEVELS = [0.22, 0.38, 0.56, 0.74, 0.88, 0.74, 0.56, 0.38, 0.22];

const PREFERRED_MIME_TYPES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/mp4',
  'audio/ogg;codecs=opus',
  'audio/wav',
];

export function pickSupportedAudioMimeType(): string {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') {
    return '';
  }
  for (const candidate of PREFERRED_MIME_TYPES) {
    try {
      if (MediaRecorder.isTypeSupported(candidate)) {
        return candidate;
      }
    } catch {
      // continue checking fallbacks
    }
  }
  return '';
}

function writeAscii(view: DataView, offset: number, text: string): void {
  for (let i = 0; i < text.length; i += 1) {
    view.setUint8(offset + i, text.charCodeAt(i));
  }
}

/**
 * Encode mono Float32 PCM samples (-1.0..1.0) into a standard 16-bit RIFF WAVE Blob.
 */
export function encodeWav16BitMono(samples: Float32Array, sampleRate = TARGET_SAMPLE_RATE): Blob {
  const numSamples = samples.length;
  const bytesPerSample = 2;
  const blockAlign = bytesPerSample;
  const byteRate = sampleRate * blockAlign;
  const dataSize = numSamples * bytesPerSample;
  const buffer = new ArrayBuffer(44 + dataSize);
  const view = new DataView(buffer);

  writeAscii(view, 0, 'RIFF');
  view.setUint32(4, 36 + dataSize, true);
  writeAscii(view, 8, 'WAVE');
  writeAscii(view, 12, 'fmt ');
  view.setUint32(16, 16, true); // PCM chunk size
  view.setUint16(20, 1, true); // AudioFormat = 1 (PCM)
  view.setUint16(22, 1, true); // NumChannels = 1 (Mono)
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, byteRate, true);
  view.setUint16(32, blockAlign, true);
  view.setUint16(34, 16, true); // BitsPerSample = 16
  writeAscii(view, 36, 'data');
  view.setUint32(40, dataSize, true);

  let offset = 44;
  for (let i = 0; i < numSamples; i += 1) {
    const clamped = Math.max(-1, Math.min(1, samples[i] || 0));
    const int16 = clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * 0x7fff);
    view.setInt16(offset, int16, true);
    offset += 2;
  }

  return new Blob([buffer], { type: 'audio/wav' });
}

function downmixToMono(audioBuffer: AudioBuffer): Float32Array {
  const channels = audioBuffer.numberOfChannels;
  const length = audioBuffer.length;
  if (channels === 1) {
    return new Float32Array(audioBuffer.getChannelData(0));
  }
  const mono = new Float32Array(length);
  for (let ch = 0; ch < channels; ch += 1) {
    const channelData = audioBuffer.getChannelData(ch);
    for (let i = 0; i < length; i += 1) {
      mono[i] += channelData[i] / channels;
    }
  }
  return mono;
}

function resampleLinear(input: Float32Array, fromRate: number, toRate: number): Float32Array {
  if (fromRate === toRate || input.length === 0) {
    return input;
  }
  const ratio = fromRate / toRate;
  const outLength = Math.max(1, Math.round(input.length / ratio));
  const output = new Float32Array(outLength);
  for (let i = 0; i < outLength; i += 1) {
    const pos = i * ratio;
    const left = Math.floor(pos);
    const right = Math.min(input.length - 1, left + 1);
    const frac = pos - left;
    output[i] = input[left] * (1 - frac) + input[right] * frac;
  }
  return output;
}

function getAudioContextConstructor(): typeof AudioContext | null {
  if (typeof window === 'undefined') return null;
  const win = window as unknown as {
    AudioContext?: typeof AudioContext;
    webkitAudioContext?: typeof AudioContext;
  };
  return win.AudioContext ?? win.webkitAudioContext ?? null;
}

/**
 * Decode a browser MediaRecorder Blob (.webm / .mp4 / .ogg) into 16kHz mono 16-bit PCM WAV
 * so both local faster-whisper and cloud Groq/Gemini STT accept it natively.
 */
export async function convertRecordedBlobToWav(
  rawBlob: Blob,
  fallbackDurationMs: number,
): Promise<{ wavBlob: Blob; rawBlob: Blob; durationMs: number }> {
  const AudioCtx = getAudioContextConstructor();
  if (!AudioCtx || rawBlob.size === 0) {
    return { wavBlob: rawBlob, rawBlob, durationMs: fallbackDurationMs };
  }

  let ctx: AudioContext | null = null;
  try {
    const arrayBuffer = await rawBlob.arrayBuffer();
    // Already a RIFF WAVE container
    if (arrayBuffer.byteLength >= 44) {
      const header = new Uint8Array(arrayBuffer, 0, 4);
      if (
        header[0] === 0x52 &&
        header[1] === 0x49 &&
        header[2] === 0x46 &&
        header[3] === 0x46
      ) {
        return {
          wavBlob: new Blob([arrayBuffer], { type: 'audio/wav' }),
          rawBlob,
          durationMs: fallbackDurationMs,
        };
      }
    }

    ctx = new AudioCtx();
    const decoded = await ctx.decodeAudioData(arrayBuffer.slice(0));
    const durationMs = Math.max(100, Math.round(decoded.duration * 1000));
    const mono = downmixToMono(decoded);
    const resampled = resampleLinear(mono, decoded.sampleRate, TARGET_SAMPLE_RATE);
    const wavBlob = encodeWav16BitMono(resampled, TARGET_SAMPLE_RATE);
    return { wavBlob, rawBlob, durationMs };
  } catch {
    return { wavBlob: rawBlob, rawBlob, durationMs: fallbackDurationMs };
  } finally {
    if (ctx) {
      try {
        await ctx.close();
      } catch {
        // ignore
      }
    }
  }
}

function computeSymmetrical9Bars(freqBytes: Uint8Array): number[] {
  const binCount = freqBytes.length;
  if (binCount === 0) return [...IDLE_LEVELS];

  // Sample 5 vocal frequency bands (low-mid to presence) and mirror symmetrically into 9 bars
  const bands = [
    [1, Math.max(2, Math.floor(binCount * 0.06))],
    [Math.max(2, Math.floor(binCount * 0.06)), Math.max(4, Math.floor(binCount * 0.14))],
    [Math.max(4, Math.floor(binCount * 0.14)), Math.max(7, Math.floor(binCount * 0.26))],
    [Math.max(7, Math.floor(binCount * 0.26)), Math.max(12, Math.floor(binCount * 0.42))],
    [Math.max(12, Math.floor(binCount * 0.42)), Math.max(18, Math.floor(binCount * 0.62))],
  ];

  const bandValues = bands.map(([start, end]) => {
    let sum = 0;
    let count = 0;
    for (let i = start; i < Math.min(binCount, end); i += 1) {
      sum += freqBytes[i];
      count += 1;
    }
    const avg = count > 0 ? sum / (count * 255) : 0;
    return Math.min(1, Math.max(0.08, Math.pow(avg * 1.65, 0.85)));
  });

  // Symmetrical 9-bar profile matching XoProse's Floating Pill HUD
  return [
    bandValues[4],
    bandValues[3],
    bandValues[2],
    bandValues[1],
    bandValues[0],
    bandValues[1],
    bandValues[2],
    bandValues[3],
    bandValues[4],
  ];
}

export interface MobileRecordingResult {
  wavBlob: Blob;
  rawBlob: Blob;
  mimeType: string;
  durationMs: number;
}

export interface ActiveMobileRecorder {
  stop: () => Promise<MobileRecordingResult>;
  cancel: () => Promise<void>;
}

/**
 * Start microphone capture with live 9-bar level callbacks and MediaRecorder chunking.
 */
export async function startMobileAudioCapture(options?: {
  onLevels?: (levels: number[]) => void;
}): Promise<ActiveMobileRecorder> {
  if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
    throw new Error(
      'Microphone access requires HTTPS or localhost/paired browser permissions.',
    );
  }

  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
      channelCount: 1,
    },
  });

  const mimeType = pickSupportedAudioMimeType();
  let recorder: MediaRecorder;
  try {
    recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
  } catch {
    recorder = new MediaRecorder(stream);
  }

  const chunks: BlobPart[] = [];
  recorder.ondataavailable = (event: BlobEvent) => {
    if (event.data && event.data.size > 0) {
      chunks.push(event.data);
    }
  };

  // Optional Web Audio live 9-bar metering
  const AudioCtx = getAudioContextConstructor();
  let audioCtx: AudioContext | null = null;
  let rafId: number | null = null;
  let disposed = false;

  if (AudioCtx && options?.onLevels) {
    try {
      audioCtx = new AudioCtx();
      const source = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 128;
      analyser.smoothingTimeConstant = 0.72;
      source.connect(analyser);
      const freqData = new Uint8Array(analyser.frequencyBinCount);
      let lastEmit = 0;

      const tick = (now: number) => {
        if (disposed) return;
        if (now - lastEmit >= 33) {
          analyser.getByteFrequencyData(freqData);
          options.onLevels?.(computeSymmetrical9Bars(freqData));
          lastEmit = now;
        }
        rafId = window.requestAnimationFrame(tick);
      };
      rafId = window.requestAnimationFrame(tick);
    } catch {
      // Metering is optional; recording still proceeds cleanly
    }
  }

  const startedAt = performance.now();
  recorder.start(200);

  const cleanupResources = async () => {
    disposed = true;
    if (rafId !== null) {
      window.cancelAnimationFrame(rafId);
      rafId = null;
    }
    for (const track of stream.getTracks()) {
      try {
        track.stop();
      } catch {
        // ignore
      }
    }
    if (audioCtx) {
      const ctxToClose = audioCtx;
      audioCtx = null;
      try {
        await ctxToClose.close();
      } catch {
        // ignore
      }
    }
  };

  return {
    stop: () =>
      new Promise<MobileRecordingResult>((resolve, reject) => {
        const finalize = async () => {
          const durationMs = Math.max(150, Math.round(performance.now() - startedAt));
          await cleanupResources();
          const effectiveType = recorder.mimeType || mimeType || 'audio/webm';
          const rawBlob = new Blob(chunks, { type: effectiveType });
          if (rawBlob.size === 0) {
            reject(new Error('Recorded audio clip was empty. Please hold or tap and speak clearly.'));
            return;
          }
          const converted = await convertRecordedBlobToWav(rawBlob, durationMs);
          resolve({
            wavBlob: converted.wavBlob,
            rawBlob: converted.rawBlob,
            mimeType: converted.wavBlob.type || effectiveType,
            durationMs: converted.durationMs,
          });
        };

        if (recorder.state === 'inactive') {
          void finalize();
          return;
        }

        recorder.onstop = () => {
          void finalize();
        };
        recorder.onerror = () => {
          void cleanupResources().then(() => {
            reject(new Error('Audio recording failed unexpectedly.'));
          });
        };

        try {
          recorder.stop();
        } catch (err) {
          void cleanupResources().then(() => {
            reject(err instanceof Error ? err : new Error(String(err)));
          });
        }
      }),
    cancel: async () => {
      try {
        if (recorder.state !== 'inactive') {
          recorder.onstop = null;
          recorder.stop();
        }
      } catch {
        // ignore
      }
      await cleanupResources();
    },
  };
}
