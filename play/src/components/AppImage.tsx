import type { ImgHTMLAttributes } from "react";
import { useImageSource } from "../net/appImages";

/** 그림 서버의 그림. 앱에서는 기기에 저장된 것을 쓴다(net/appImages.ts). */
export function AppImage({ src, ...rest }: Omit<ImgHTMLAttributes<HTMLImageElement>, "src"> & { src: string }) {
  return <img {...rest} src={useImageSource(src)} />;
}
