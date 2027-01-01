import { expect, test } from '@playwright/test'

test('a driver is added, edited, rostered off and given an incident', async ({ page }, info) => {
  const name = `E2E Driver ${info.project.name}`
  await page.goto('/login')
  await page.getByLabel('Username or email').fill(process.env.E2E_USERNAME!)
  await page.getByLabel('Password', { exact: true }).fill(process.env.E2E_PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Operations Overview' })).toBeVisible()
  await page.goto('/drivers')

  const dialog = page.getByRole('dialog')
  await page.getByRole('button', { name: 'Add driver' }).click()
  await dialog.getByLabel('Full name').fill(name)
  await dialog.getByLabel('Licence number').fill(`E2E-${info.project.name}`)
  await dialog.getByRole('button', { name: 'Save driver' }).click()
  await expect(dialog).toBeHidden()
  await page.getByRole('link', { name }).click()

  await page.getByRole('button', { name: 'Edit' }).click()
  await dialog.getByLabel('Licence class (optional)').fill('CE')
  await dialog.getByRole('button', { name: 'Save driver' }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByText('CE', { exact: true })).toBeVisible()

  await page.getByLabel('Availability').selectOption('on_leave')
  await expect(page.getByText('Availability updated')).toBeVisible()

  await page.getByRole('button', { name: 'Report incident' }).click()
  await dialog.getByLabel('What happened').fill('Reversed into the gate post')
  await dialog.getByRole('button', { name: 'Save incident' }).click()
  await expect(dialog).toBeHidden()
  await page.getByRole('button', { name: 'Resolve' }).click()
  await page.getByPlaceholder('How was it resolved?').fill('Post repaired')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText('Resolved: Post repaired')).toBeVisible()

  await page.goto('/deliveries')
  await expect(page.getByRole('heading', { name: 'Delivery Monitor', level: 1 })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Orders at risk' })).toBeVisible()
  const overflow = await page.evaluate<number>('document.documentElement.scrollWidth - window.innerWidth')
  expect(overflow).toBeLessThanOrEqual(0)
})
