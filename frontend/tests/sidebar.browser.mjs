import assert from 'node:assert/strict'

// Pass a signed-in Playwright page on /cellTracking with the trial's completed demo task.
// The test navigates only. It never submits uploads, edits tasks or changes storage.
export async function checkSidebar(page) {
  const sidebar = page.locator('aside.sidebar')
  const wordmark = sidebar.locator('h1')
  const record = sidebar.locator('.record-name').first()
  const taskId = await sidebar.locator('.record-video').first().getAttribute('title')
  assert.ok(taskId)
  const homeWidth = await sidebar.evaluate(el => el.offsetWidth)
  const palette = () => page.evaluate(() => {
    const css = getComputedStyle(document.documentElement)
    return ['--wb-bg', '--wb-paper', '--wb-teal'].map(key => css.getPropertyValue(key).trim())
  })
  const theme = await palette()
  assert.ok(theme.every(Boolean))
  const routes = [
    ['.btn-manage-resource', '/resource-manage', '视频管理'],
    ['.btn-export', '/import', '导入分析数据'],
    ['a[href="/projects"]', '/projects', '科研项目'],
    ['a[href="/storage"]', '/storage', '存储管理'],
    ['.btn-new-analysis', '/upload', '上传视频文件'],
    ['.btn-compare', '/compare', '对比分析'],
  ]
  await record.click()
  for (const [selector, path, heading] of routes) {
    await page.locator('.workbench').waitFor()
    const link = sidebar.locator(selector)
    await link.click()
    await page.waitForURL('**' + path)
    await page.locator('main').getByText(heading, { exact: true }).first().waitFor()
    assert.match(await wordmark.innerText(), /慧眼识胞/, path)
    assert.equal(await sidebar.evaluate(el => el.offsetWidth), homeWidth, path)
    assert.equal(await link.getAttribute('aria-current'), 'page', path)
    assert.deepEqual(await palette(), theme, path)
    await page.locator('.floating-window.docked').waitFor()
    assert.ok(await page.locator('.floating-window').evaluate(el => {
      const dock = el.getBoundingClientRect()
      const main = document.querySelector('main').getBoundingClientRect()
      return dock.right <= main.left && dock.left >= 0
    }), path + ' assistant should leave the content area clear')
    if (path === '/compare') {
      await record.click()
      await page.getByText('记录 A', { exact: true }).waitFor()
      assert.equal(new URL(page.url()).pathname, path)
    }
    if (path === '/projects') {
      await page.locator('main').getByText('返回分析', { exact: true }).click()
    } else if (path === '/storage') {
      await sidebar.locator('.wordmark').click()
    } else {
      await page.goBack()
    }
    await page.waitForURL('**/cellTracking')
    await page.locator('.workbench').waitFor()
    assert.equal(await sidebar.locator('.record-item.active .record-video').getAttribute('title'), taskId, path)
  }
}

// Same one-task fixture. Check the app while resizing an open results page.
export async function checkResponsiveWorkspace(page) {
  const original = page.viewportSize()
  const side = page.locator('aside.sidebar')
  const testWidth = async width => {
    await page.setViewportSize({ width, height: 820 })
    await page.waitForFunction(small => document.querySelector('aside.sidebar')
      .classList.contains('collapsed') === small, width < 980)
    await side.evaluate(el => Promise.all(el.getAnimations().map(anim => anim.finished)))
    const clipped = await page.evaluate(() => {
      const containers = 'main, .page-body, .sheet, .result-content, .detail-content, .detail-video-controls'
      return Array.from(document.querySelectorAll(containers))
        .filter(el => el.scrollWidth > el.clientWidth + 2)
        .map(el => el.className)
    })
    assert.deepEqual(clipped, [], String(width))
  }
  try {
    await page.locator('.result-header nav').getByText('逐帧分析', { exact: true }).click()
    await page.locator('.detail-video-controls').waitFor()
    await testWidth(870)
    await testWidth(390)
    await side.locator('.btn-collapse').click()
    await side.locator('.btn-manage-resource').click()
    await page.locator('.video-manage-wrapper').waitFor()
    await testWidth(390)
    await side.locator('.btn-collapse').click()
    await side.locator('.record-name').first().click()
    await page.locator('.result-header nav').getByText('动态标注', { exact: true }).click()
    await page.locator('.workbench').waitFor()
  } finally {
    await page.setViewportSize(original)
    await side.locator('.wordmark').waitFor()
  }
}
