import { describe, expect, it } from "vitest";

import { chartCss } from "./chart-css";

const THEMES = { light: "", dark: ".dark" };

describe("chartCss", () => {
  it("writes ordinary colours for each theme", () => {
    const css = chartCss("chart-r1", THEMES, [
      ["accept", { color: "hsl(120 50% 40% / 80%)" }],
      ["abstain", { theme: { light: "#fff", dark: "var(--x)" } }],
    ]);
    expect(css).toContain("[data-chart=chart-r1] {");
    expect(css).toContain("--color-accept: hsl(120 50% 40% / 80%);");
    expect(css).toContain("--color-abstain: #fff;");
    expect(css).toContain("--color-abstain: var(--x);");
  });

  it.each(["</style><script>alert(1)</script>", "red; } body { display: none", "red /* x"])(
    "leaves out a colour that would break out: %s",
    (color) => {
      const css = chartCss("chart-r1", THEMES, [
        ["bad", { color }],
        ["good", { color: "red" }],
      ]);
      expect(css).not.toContain("--color-bad");
      expect(css).toContain("--color-good: red;");
    },
  );

  it("leaves out a key that is not a name, and refuses an unsafe id", () => {
    expect(chartCss("chart-r1", THEMES, [["a:b}", { color: "red" }]])).not.toContain("red");
    expect(chartCss("x] * {", THEMES, [["a", { color: "red" }]])).toBe("");
  });
});
