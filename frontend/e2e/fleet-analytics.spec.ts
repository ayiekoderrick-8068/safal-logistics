import { expect, test } from '@playwright/test'

test('fleet analytics filters and exports, and notification settings save', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Username or email').fill(process.env.E2E_USERNAME!)
  await page.getByLabel('Password', { exact: true }).fill(process.env.E2E_PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Operations Overview' })).toBeVisible()

  await page.goto('/fleet-analytics')
  await expect(page.getByRole('article', { name: 'Completed deliveries' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'By truck' })).toBeVisible()
  await page.getByLabel('Truck').selectOption({ index: 1 })
  await expect(page.getByRole('row')).toHaveCount(2)
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Export CSV' }).click()
  expect((await download).suggestedFilename()).toMatch(/^logitrack-fleet-.*\.csv$/)
  let overflow = await page.evaluate<number>('document.documentElement.scrollWidth - window.innerWidth')
  expect(overflow).toBeLessThanOrEqual(0)

  await page.goto('/notifications')
  await page.getByLabel('Which alerts to send').selectOption('warning')
  await expect(page.getByText('Preference saved')).toBeVisible()
  await expect(page.getByLabel('Which alerts to send')).toHaveValue('warning')
  overflow = await page.evaluate<number>('document.documentElement.scrollWidth - window.innerWidth')
  expect(overflow).toBeLessThanOrEqual(0)
})
