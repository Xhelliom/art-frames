"""The fork's own workflows for the layouts imported into art-frames-layouts/.

GitHub ignores the workflows inside that folder, so the root ones test and publish the layouts.
These tests read the files as text: the project has no YAML parser.
"""

import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
LAYOUTS = ["morning", "news", "weather"]


def workflow(name):
    return (WORKFLOWS / name).read_text()


def job(name):
    """The lines of one job of homelab-images.yml, up to the next job."""
    jobs = workflow("homelab-images.yml").split("\njobs:\n", 1)[1]
    match = re.search(rf"^  {re.escape(name)}:\n(.*?)(?=^  [\w-]+:\n|\Z)", jobs, re.S | re.M)
    assert match, f"No {name} job"
    return match.group(1)


def test_a_pull_request_on_a_layout_runs_the_layout_tests():
    checks = workflow("homelab-layouts-checks.yml")
    assert re.search(r"^on:\n  pull_request:\n    paths: \['art-frames-layouts/\*\*'\]$", checks, re.M)
    assert "working-directory: art-frames-layouts" in checks
    assert "npm run validate" in checks
    assert "npm run test:scripts" in checks
    # Every folder under layouts/ is tested, so a new layout needs no change here.
    assert "for dir in layouts/*/" in checks
    assert "fromJSON(needs.catalog.outputs.layouts)" in checks
    assert 'npm --prefix "layouts/${{ matrix.layout }}" ci' in checks
    assert 'npm --prefix "layouts/${{ matrix.layout }}" test' in checks


def test_the_layouts_are_tested_before_they_are_built():
    tests = job("layouts-test")
    assert f"layout: [{', '.join(LAYOUTS)}]" in tests
    assert "npm run validate" in tests
    assert 'npm --prefix "layouts/${{ matrix.layout }}" test' in tests
    assert "needs: [version, layouts-test]" in job("layouts-build")


def test_the_three_layouts_are_built_for_both_platforms_with_the_app_version():
    build = job("layouts-build")
    assert f"layout: [{', '.join(LAYOUTS)}]" in build
    assert "linux/amd64" in build and "linux/arm64" in build
    assert "context: art-frames-layouts/layouts/${{ matrix.layout }}\n" in build
    assert "org.opencontainers.image.version=${{ needs.version.outputs.version }}" in build
    assert (
        "tags: ${{ env.REGISTRY }}/art-frames-layout-${{ matrix.layout }}"
        ":${{ needs.version.outputs.version }}-${{ matrix.platform.arch }}\n"
    ) in build
    publish = job("layouts-publish")
    assert "needs: [version, layouts-build]" in publish
    assert f"layout: [{', '.join(LAYOUTS)}]" in publish
    assert "IMAGE: ${{ env.REGISTRY }}/art-frames-layout-${{ matrix.layout }}\n" in publish
    assert '"$IMAGE:$VERSION-amd64" "$IMAGE:$VERSION-arm64"' in publish
    for layout in LAYOUTS:
        assert (ROOT / "art-frames-layouts" / "layouts" / layout / "Dockerfile").is_file()


def test_the_app_images_do_not_wait_for_the_layouts():
    assert "needs: [version, test]" in job("build")
    assert "needs: [version, build]" in job("publish")
    assert "name: [art-frames, art-frames-renderer-static]" in job("publish")


def test_the_homelab_workflows_pin_every_action():
    for name in ["homelab-images.yml", "homelab-layouts-checks.yml"]:
        uses = re.findall(r"uses: (\S+)", workflow(name))
        assert uses
        for action in uses:
            assert re.search(r"@[0-9a-f]{40}$", action), action
