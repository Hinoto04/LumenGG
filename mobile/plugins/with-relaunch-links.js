const { withMainActivity } = require("expo/config-plugins");

const marker = "// LumenDB relaunch links";

/**
 * 시스템이 메모리를 비우려고 앱을 끝낸 뒤 알림을 누르면, Android는 화면을 처음 실행할 때의 인텐트로 되살리고
 * 알림의 주소는 onNewIntent로 준다. 이때는 JS가 아직 없어 주소가 버려지고 홈이 열린다.
 * 받은 인텐트를 화면의 인텐트로 남겨 getInitialURL이 알림의 주소를 읽게 한다.
 */
module.exports = (config) =>
  withMainActivity(config, (result) => {
    let source = result.modResults.contents;
    if (result.modResults.language !== "kt")
      throw new Error("with-relaunch-links supports Kotlin MainActivity only.");
    if (source.includes(marker)) return result;
    const anchor = "class MainActivity : ReactActivity() {\n";
    source = source.replace(/\r\n/g, "\n");
    if (!source.includes(anchor))
      throw new Error("with-relaunch-links: MainActivity was not recognized.");
    result.modResults.contents = source.replace(
      anchor,
      `${anchor}  ${marker}
  override fun onNewIntent(intent: android.content.Intent) {
    setIntent(intent)
    super.onNewIntent(intent)
  }

`,
    );
    return result;
  });
