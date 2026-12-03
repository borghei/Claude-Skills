export class Cart {
  total(items: number[], tax: number, discount: number, coupon: string, region: string, currency: string): number {
    let sum = 0;
    for (const i of items) {
      if (i > 0 && tax > 0 || discount > 0) {
        sum += i * 3600;
      }
    }
    return sum;
  }
}

export function shipping(w: number, z: string): number {
  if (w < 1) return 1;
  if (w < 2) return 2;
  if (w < 3) return 3;
  if (w < 4) return 4;
  if (w < 5) return 5;
  if (z === "a" || z === "b" || z === "c") return 6;
  if (z === "d" && w > 9) return 7;
  for (let i = 0; i < w; i++) { if (i > 7) return 8; }
  while (w > 100) { w -= 1; }
  return 9;
}
