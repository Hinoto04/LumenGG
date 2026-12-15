import "./styles.css";

// 시작 파일(play.js)은 아무것도 내보내지 않고 시작 조각만 부른다. 템플릿이 play.js?v=…로 불러오므로,
// 다른 조각이 play.js에서 공용 코드를 가져오면 주소가 달라 play.js가 한 번 더 실행된다(vite.config.ts manualChunks).
void import("./start");
