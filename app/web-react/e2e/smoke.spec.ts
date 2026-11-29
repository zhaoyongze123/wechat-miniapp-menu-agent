import { expect, test } from '@playwright/test'

/**
 * 真实 Chromium 前后端联调冒烟 E2E：
 * 1. 校验首屏及核心路由在真实浏览器中渲染正常，无未捕获异常、无 console.error、无 4xx/5xx；
 * 2. 校验真实写操作闭环（保存邮件告警配置 PUT /api/notifications/email）：携带 JSON Content-Type
 *    与会话令牌并返回 2xx，防止单测 Mock 放过 422 参数错误（#163）。
 * 运行前由脚本或 CI 在隔离临时目录启动本地 FastAPI（默认 http://127.0.0.1:18765）。
 */
test('控制台首屏与核心路由真实渲染无白屏、无 4xx/5xx 与运行时报错', async ({ page }) => {
  const pageErrors: string[] = []
  const consoleErrors: string[] = []
  const badResponses: string[] = []

  page.on('pageerror', (err) => pageErrors.push(err.message))
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text())
  })
  page.on('response', (res) => {
    if (res.status() >= 400) badResponses.push(`${res.status()} ${res.request().method()} ${res.url()}`)
  })

  for (const route of ['/', '/#/settings', '/#/diagnostics', '/#/task-center']) {
    await page.goto(route, { waitUntil: 'domcontentloaded' })
    await expect(page.locator('#root')).not.toBeEmpty()
    await page.waitForTimeout(300)
    const rootHtml = await page.locator('#root').innerHTML()
    expect(rootHtml.trim().length, `路由 ${route} 渲染为空白页`).toBeGreaterThan(20)
  }

  expect(pageErrors, `未捕获页面异常: ${pageErrors.join(' | ')}`).toEqual([])
  expect(consoleErrors, `浏览器 console.error: ${consoleErrors.join(' | ')}`).toEqual([])
  expect(badResponses, `存在 4xx/5xx 响应: ${badResponses.join(' | ')}`).toEqual([])
})

test('设置页邮件告警真实保存闭环：携带 JSON Content-Type 返回 200', async ({ page }) => {
  const pageErrors: string[] = []
  page.on('pageerror', (err) => pageErrors.push(err.message))

  await page.goto('/#/settings', { waitUntil: 'domcontentloaded' })
  await page.getByRole('button', { name: /通知与提醒/ }).click()

  const saveButton = page.getByRole('button', { name: '保存邮件配置' })
  await expect(saveButton).toBeVisible()

  const [response] = await Promise.all([
    page.waitForResponse(
      (res) => res.url().includes('/api/notifications/email') && res.request().method() === 'PUT',
    ),
    saveButton.click(),
  ])

  const reqHeaders = response.request().headers()
  expect(reqHeaders['content-type'] ?? '').toContain('application/json')
  expect(reqHeaders['x-capture-token'] ?? '').not.toBe('')
  expect(response.status(), `保存邮件配置返回异常状态码 ${response.status()}`).toBe(200)
  expect(pageErrors, `未捕获页面异常: ${pageErrors.join(' | ')}`).toEqual([])
})
