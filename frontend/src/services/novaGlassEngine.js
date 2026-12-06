/**
 * NOVA Glass Engine — Universal Hardware Detection & Fallback Orchestrator
 * Automatically probes host GPU capability in 0ms and negotiates the highest
 * supported Liquid Glass rendering tier for the NOVA Bronze theme.
 *
 * Fallback Hierarchy:
 * Tier 1: WebGPU (WGSL Native Shaders + Snell Ray Tracing)
 * Tier 2: WebGL2 (GLSL 300 es Multi-pass FBO Ping-Pong)
 * Tier 3: Three.js / WebGL1 (Analytical Surface Derivative Ray Tracing)
 * Tier 4: SVG Filter (Chromium feDisplacementMap Raster Matrix)
 * Tier 5: Pure CSS3 (Multi-tier Backdrop Blur + Caustic Insets)
 */

export const GLASS_TIERS = {
  WEBGPU: 'webgpu',
  WEBGL2: 'webgl2',
  THREE: 'three',
  SVG: 'svg',
  CSS: 'css',
};

let cachedProfile = null;

export function detectHardwareTier() {
  if (cachedProfile) return cachedProfile;

  const hasWebGPU = typeof navigator !== 'undefined' && 'gpu' in navigator;
  const hasWebGL2 = typeof window !== 'undefined' && !!window.WebGL2RenderingContext;
  const hasWebGL = typeof window !== 'undefined' && !!window.WebGLRenderingContext;
  const hasSVG = typeof window !== 'undefined' && typeof SVGFEDisplacementMapElement !== 'undefined';
  const hasCSS = typeof window !== 'undefined' && typeof CSS !== 'undefined' && CSS.supports('backdrop-filter', 'blur(10px)');

  let tier;
  let label;
  let dispersion;
  let dynamicGlare;
  let qualityFactor;

  if (hasWebGPU) {
    tier = GLASS_TIERS.WEBGPU;
    label = 'PREMIUM / WEBGPU';
    dispersion = true;
    dynamicGlare = true;
    qualityFactor = 1.0;
  } else if (hasWebGL2) {
    tier = GLASS_TIERS.WEBGL2;
    label = 'STANDARD / WEBGL2';
    dispersion = true;
    dynamicGlare = true;
    qualityFactor = 0.95;
  } else if (hasWebGL) {
    tier = GLASS_TIERS.THREE;
    label = 'ARCHIS / THREE.JS';
    dispersion = false;
    dynamicGlare = true;
    qualityFactor = 0.85;
  } else if (hasSVG) {
    tier = GLASS_TIERS.SVG;
    label = 'SVG / ARCHIS VAZE';
    dispersion = false;
    dynamicGlare = false;
    qualityFactor = 0.75;
  } else {
    tier = GLASS_TIERS.CSS;
    label = 'CSS / BASIC';
    dispersion = false;
    dynamicGlare = false;
    qualityFactor = 0.65;
  }

  cachedProfile = {
    tier,
    label,
    dispersion,
    dynamicGlare,
    qualityFactor,
    hasWebGPU,
    hasWebGL2,
    hasWebGL,
    hasSVG,
    hasCSS,
  };

  // Sync with document element attributes for global CSS tier cascade
  if (typeof document !== 'undefined') {
    document.documentElement.setAttribute('data-glass-tier', tier);
  }

  return cachedProfile;
}

/**
 * Initializes the Nova Glass Engine on startup
 */
export function initNovaGlassEngine() {
  const profile = detectHardwareTier();
  return profile;
}
