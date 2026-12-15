/**
 * 연출 편집기에 직접 넣는 그림. 브라우저에서 webp로 줄여(긴 변 최대 MAX_SIDE) data URL로 보관하고,
 * 내보낸 파일에 함께 담긴다. 반영할 때 play/public/effects/<이름>.webp로 옮긴다.
 */

const MAX_SIDE = 768;

/** 파일 이름 → 그림 이름(영문 소문자·숫자·_) */
export function assetName(fileName: string, taken: Set<string>): string {
  const base =
    fileName
      .replace(/\.[^.]+$/, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "") || "image";
  let name = base;
  for (let i = 2; taken.has(name); i++) name = `${base}_${i}`;
  return name;
}

function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("그림을 읽지 못했습니다"));
    image.src = url;
  });
}

/** 그림 파일을 webp data URL로 바꾼다 */
export async function toWebp(file: File): Promise<string> {
  const source = URL.createObjectURL(file);
  try {
    const image = await loadImage(source);
    const ratio = Math.min(1, MAX_SIDE / Math.max(image.naturalWidth, image.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.naturalWidth * ratio));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * ratio));
    canvas.getContext("2d")!.drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/webp", 0.9);
  } finally {
    URL.revokeObjectURL(source);
  }
}

/** 그림의 가로세로 비(너비/높이) */
export async function aspectOf(url: string): Promise<number> {
  const image = await loadImage(url);
  return image.naturalWidth / Math.max(1, image.naturalHeight);
}

export const isImageFile = (file: File) => /^image\/(png|webp|jpeg|gif)$/.test(file.type);

/** data URL의 대략 크기(KB) */
export const sizeKb = (url: string) => Math.round((url.length * 3) / 4 / 1024);
