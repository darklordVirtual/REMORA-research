// The chart colours are written into a <style> element, where React escapes
// nothing. A value that could end the declaration, the rule or the element is
// left out, so a config built from data cannot add CSS or markup.

interface ChartColor {
  color?: string;
  theme?: Record<string, string>;
}

const BREAKS_OUT = /[<>{};\\\n\r]|\/\*/;

export function chartCss(
  id: string,
  themes: Record<string, string>,
  colors: [string, ChartColor][],
): string {
  if (!/^[^\s"'\]<>{};\\]+$/.test(id)) return "";
  return Object.entries(themes)
    .map(([theme, prefix]) => {
      const lines = colors.flatMap(([key, item]) => {
        const color = item.theme?.[theme] || item.color;
        if (!color || !/^[\w-]+$/.test(key) || BREAKS_OUT.test(color)) return [];
        return [`  --color-${key}: ${color};`];
      });
      return `\n${prefix} [data-chart=${id}] {\n${lines.join("\n")}\n}\n`;
    })
    .join("\n");
}
