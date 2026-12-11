import * as THREE from 'three';

export type SpatialFinish = 'slate' | 'platinum' | 'blueprint';

export function detectSoftwareWebGL(): boolean {
  try {
    const probeCanvas = document.createElement('canvas');
    const gl = probeCanvas.getContext('webgl2') || probeCanvas.getContext('webgl');
    if (!gl) return true;
    const ext = gl.getExtension('WEBGL_debug_renderer_info');
    const param = ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER;
    const gpu = String(gl.getParameter(param) || '');
    gl.getExtension('WEBGL_lose_context')?.loseContext();
    return /SwiftShader|llvmpipe|softpipe|Software|Basic Render/i.test(gpu);
  } catch {
    return true;
  }
}

export function createArchitecturalGridTexture(
  isDark: boolean,
  finish: SpatialFinish,
  maxAnisotropy: number
): THREE.CanvasTexture {
  const size = 512;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d')!;

  const bg =
    finish === 'blueprint'
      ? '#0a1628'
      : finish === 'platinum'
        ? isDark
          ? '#121824'
          : '#eaedf4'
        : isDark
          ? '#080b12'
          : '#eef2f9';
  const minor =
    finish === 'blueprint'
      ? 'rgba(87, 152, 255, 0.14)'
      : isDark
        ? 'rgba(148, 163, 184, 0.08)'
        : 'rgba(15, 23, 42, 0.06)';
  const major =
    finish === 'blueprint'
      ? 'rgba(87, 152, 255, 0.34)'
      : isDark
        ? 'rgba(87, 152, 255, 0.22)'
        : 'rgba(37, 99, 235, 0.16)';

  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, size, size);

  const step = size / 8;
  ctx.strokeStyle = minor;
  ctx.lineWidth = 1;
  for (let i = 0; i <= 8; i++) {
    const p = i * step + 0.5;
    ctx.beginPath();
    ctx.moveTo(p, 0);
    ctx.lineTo(p, size);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(0, p);
    ctx.lineTo(size, p);
    ctx.stroke();
  }

  ctx.strokeStyle = major;
  ctx.lineWidth = 1.5;
  ctx.strokeRect(0.75, 0.75, size - 1.5, size - 1.5);

  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(28, 28);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = Math.max(1, maxAnisotropy);
  return tex;
}

export function createRadialShadowTexture(): THREE.CanvasTexture {
  const size = 256;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d')!;
  const grad = ctx.createRadialGradient(size / 2, size / 2, 8, size / 2, size / 2, size / 2);
  grad.addColorStop(0, 'rgba(0, 0, 0, 0.52)');
  grad.addColorStop(0.55, 'rgba(0, 0, 0, 0.22)');
  grad.addColorStop(1, 'rgba(0, 0, 0, 0)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export function fileAccentHex(filePath: string): number {
  const lower = filePath.toLowerCase();
  if (lower.endsWith('.py')) return 0x3b82f6;
  if (lower.endsWith('.ts') || lower.endsWith('.tsx')) return 0x0ea5e9;
  if (lower.endsWith('.js') || lower.endsWith('.jsx')) return 0xf59e0b;
  if (lower.endsWith('.css') || lower.endsWith('.html')) return 0x8b5cf6;
  if (lower.endsWith('.json') || lower.endsWith('.toml') || lower.endsWith('.yml')) return 0x10b981;
  if (lower.endsWith('.md')) return 0x94a3b8;
  return 0x64748b;
}

export interface FinishPalette {
  sceneBg: number;
  islandBase: number;
  islandDeck: number;
  metalRing: number;
  wireframe: boolean;
}

export function getFinishPalette(finish: SpatialFinish, isDark: boolean): FinishPalette {
  if (finish === 'blueprint') {
    return {
      sceneBg: 0x071221,
      islandBase: 0x102744,
      islandDeck: 0x0c1d34,
      metalRing: 0x5798ff,
      wireframe: true,
    };
  }
  if (finish === 'platinum') {
    return {
      sceneBg: isDark ? 0x101521 : 0xe8ecf5,
      islandBase: isDark ? 0x263147 : 0xc5cedd,
      islandDeck: isDark ? 0x1c2434 : 0xf4f7fc,
      metalRing: isDark ? 0xd2dae8 : 0x5b6b84,
      wireframe: false,
    };
  }
  return {
    sceneBg: isDark ? 0x080a0f : 0xebeff7,
    islandBase: isDark ? 0x182032 : 0xcbd3e1,
    islandDeck: isDark ? 0x111724 : 0xf8fafd,
    metalRing: isDark ? 0x8b9cb8 : 0x475569,
    wireframe: false,
  };
}
