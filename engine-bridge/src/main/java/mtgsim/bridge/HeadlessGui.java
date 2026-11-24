package mtgsim.bridge;

import forge.GuiDesktop;

/** Forge's desktop GUI interface, minus the display, with the assets folder taken from a property. */
public final class HeadlessGui extends GuiDesktop {
    private final String assetsDir;

    public HeadlessGui(String assetsDir) {
        this.assetsDir = assetsDir.endsWith("/") ? assetsDir : assetsDir + "/";
    }

    @Override
    public String getAssetsDir() {
        return assetsDir;
    }
}
