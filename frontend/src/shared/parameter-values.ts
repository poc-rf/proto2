const decimalLiteral = /^([+-]?)(?:(0|[1-9]\d*)(?:\.(\d*))?|\.(\d+))(?:[eE]([+-]?\d+))?$/;
const cdFormat = new Intl.NumberFormat("ko", {
  maximumFractionDigits: 6,
  useGrouping: false,
  signDisplay: "negative",
});

function kind(raw: string | number | null | undefined): "missing" | "blank" | "number" | "text" {
  if (raw == null) return "missing";
  if (raw === "") return "blank";
  return decimalLiteral.test(String(raw)) ? "number" : "text";
}

interface DecimalParts {
  coefficient: bigint;
  exponent: bigint;
}

function decimal(raw: string): DecimalParts {
  const match = decimalLiteral.exec(raw);
  if (!match) throw new Error("Invalid numeric parameter: " + raw);
  const [, sign, integer = "", fraction = "", fractionOnly = "", exponent = "0"] = match;
  const decimals = fraction || fractionOnly;
  return {
    coefficient: BigInt(sign + integer + decimals),
    exponent: BigInt(exponent) - BigInt(decimals.length),
  };
}

function order<T extends string | bigint | number>(left: T, right: T) {
  if (left < right) return -1;
  if (left > right) return 1;
  return 0;
}

function compare(left: DecimalParts, right: DecimalParts) {
  const leftSign = order(left.coefficient, 0n);
  const rightSign = order(right.coefficient, 0n);
  if (leftSign !== rightSign || leftSign === 0) return order(leftSign, rightSign);
  const a = left.coefficient.toString().replace("-", "");
  const b = right.coefficient.toString().replace("-", "");
  // Compare scientific orders first, so a large written exponent never expands into zeros.
  const magnitude = order(left.exponent + BigInt(a.length), right.exponent + BigInt(b.length));
  if (magnitude) return leftSign * magnitude;
  const width = Math.max(a.length, b.length);
  return order(a.padEnd(width, "0"), b.padEnd(width, "0")) * leftSign || 0;
}

function compareNumbers(left: string, right: string) {
  return compare(decimal(left), decimal(right));
}

function isNumericString(value: string): value is Intl.StringNumericLiteral {
  return /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(value);
}
function formatCD(value: string | number): string {
  if (typeof value === "string" && isNumericString(value)) return cdFormat.format(value);
  return cdFormat.format(Number(value));
}
const parameterValues = Object.freeze({ kind, compareNumbers, formatCD });
declare global {
  interface Window {
    recipeforgeParameterValues: typeof parameterValues;
  }
  var recipeforgeParameterValues: typeof parameterValues;
}
globalThis.recipeforgeParameterValues = parameterValues;
