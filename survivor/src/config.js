export const PRESETS = {
  low:    { maxPixelRatio: 1,    samples: 0, shadow: 1024, ao: false, ssr: false, motionBlur: false, bloom: true },
  medium: { maxPixelRatio: 1,    samples: 2, shadow: 2048, ao: true,  ssr: false, motionBlur: true,  bloom: true },
  high:   { maxPixelRatio: 1.25, samples: 4, shadow: 4096, ao: true,  ssr: true,  motionBlur: true,  bloom: true },
  ultra:  { maxPixelRatio: 2,    samples: 4, shadow: 4096, ao: true,  ssr: true,  motionBlur: true,  bloom: true },
};
export const PRESET_ORDER = ['low', 'medium', 'high', 'ultra'];
