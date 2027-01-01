import type { Metadata } from 'next'
import { TextPage } from '@/components/text-page'

export const metadata: Metadata = {
  title: 'Privacy policy | Service_RAG',
  description: 'What Service_RAG keeps, who else sees it, and how to delete it.',
}

export default function PrivacyPage() {
  return (
    <TextPage title="Privacy policy" updated="2 January 2027">
      <p>
        Service_RAG answers questions about the PDFs you add and shows the pages each answer comes from. This page says
        what it keeps, who else sees it, and how you can delete it.
      </p>

      <h2>What the site keeps</h2>
      <ul>
        <li>Your username and security question. Your password and the answer to that question are kept only as hashes, which cannot be turned back into text.</li>
        <li>The PDFs you add, their text and their table of contents.</li>
        <li>Your chats.</li>
        <li>How many questions you ask each day and what answering them costs, because both have a daily limit.</li>
        <li>A copy of recent answers, for about a day, so that the same question is answered faster.</li>
        <li>Technical logs, such as the time of a request. The company that hosts the site may also log your internet address.</li>
      </ul>
      <p>
        Your browser keeps one cookie that keeps you logged in for up to seven days, and your choice of dark or light
        mode. The site has no ads and no tracking.
      </p>

      <h2>Google Drive</h2>
      <p>
        You can add PDFs from Google Drive. Google then asks you to allow access, and the site can open{' '}
        <strong>only the files you pick</strong>. It cannot see the rest of your Drive.
      </p>
      <ul>
        <li><strong>Use:</strong> your browser copies the files you pick from Google to this site. They are used only to answer your questions.</li>
        <li><strong>Storage:</strong> the copies are kept like any other PDF you add. The access itself stays in your browser while the page is open, and the site&apos;s server never receives it.</li>
        <li><strong>Sharing:</strong> OpenAI receives text from these files and the hosting company stores them, as described below. They are not sold, used for ads or used by this site to train AI models.</li>
      </ul>
      <p>
        You can withdraw the access at any time in{' '}
        <a href="https://myaccount.google.com/connections">your Google Account</a>. Files you have already added stay here
        until you delete them.
      </p>

      <h2>Who else sees your data</h2>
      <ul>
        <li><strong>OpenAI</strong> receives your questions and text from your PDFs, because its models write the answers. Its <a href="https://openai.com/policies/privacy-policy/">privacy policy</a> says how it handles them.</li>
        <li><strong>The hosting company</strong> stores the site&apos;s data on its servers.</li>
        <li><strong>The people who run this site</strong> can reach the data on its server.</li>
      </ul>
      <p>Other users cannot see your documents or chats.</p>

      <h2>Deleting your data</h2>
      <p>
        You can delete each document on the Documents page and each chat in the sidebar. Deleting a document does not
        delete the chats about it. To have your whole account deleted, ask as described below.
      </p>
    </TextPage>
  )
}
