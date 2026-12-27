/** @odoo-module */

/**
 * 判斷顏色是否為淺色（用於決定文字顏色）；兩種格式都比較感知亮度，黃、綠色的亮度比同樣 lightness 的藍色高
 * 支援 Hex 和 HSL 格式
 * @param {string} color - Hex color string (e.g., "#ffffff") or HSL string (e.g., "hsl(180, 70%, 50%)")
 * @returns {boolean} - True if the color is light, false otherwise
 */
export function isLightColor(color) {
  if (!color || typeof color !== 'string') return false;

  // Handle HSL format: hsl(hue, saturation%, lightness%)
  const hslMatch = color.match(/hsl\(\s*(\d+)\s*,\s*(\d+)%\s*,\s*(\d+)%\s*\)/i);
  if (hslMatch) {
    const [hue, saturation, lightness] = hslMatch.slice(1).map(Number);
    const amplitude = (saturation / 100) * Math.min(lightness / 100, 1 - lightness / 100);
    const channel = (n) => {
      const k = (n + hue / 30) % 12;
      return lightness / 100 - amplitude * Math.max(-1, Math.min(k - 3, 9 - k, 1));
    };
    return 0.299 * channel(0) + 0.587 * channel(8) + 0.114 * channel(4) > 0.5;
  }

  // Handle Hex format
  const hex = color.replace('#', '');
  if (hex.length !== 6) return false;
  const r = parseInt(hex.substr(0, 2), 16);
  const g = parseInt(hex.substr(2, 2), 16);
  const b = parseInt(hex.substr(4, 2), 16);
  const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return luminance > 0.5;
}
