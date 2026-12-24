import type { Metadata } from "next";
import Link from "next/link";
import { ContactText, LegalPage } from "../r3/Legal";

export const metadata: Metadata = { title: "Điều khoản sử dụng – ScholarLens" };

export default function TermsPage() {
  return (
    <LegalPage title="Điều khoản sử dụng" current="terms">
      <p>Khi sử dụng ScholarLens, bạn đồng ý với các điều khoản dưới đây và với <Link href="/privacy">Chính sách quyền riêng tư</Link>.</p>

      <h2>1. ScholarLens là gì</h2>
      <p>
        ScholarLens là sản phẩm đồ án tốt nghiệp, hỗ trợ sinh viên Đại học Bách khoa Hà Nội (HUST) tra cứu học bổng và chương
        trình trao đổi quốc tế. Dịch vụ miễn phí và phục vụ mục đích học tập, tham khảo.
      </p>
      <p>
        <strong>ScholarLens không đại diện cho HUST hay bất kỳ đơn vị cấp học bổng, trường đối tác nào.</strong> ScholarLens
        không tiếp nhận hồ sơ, không xét tuyển và không thay thế thông báo chính thức.
      </p>

      <h2>2. Phạm vi dữ liệu và giới hạn cập nhật</h2>
      <ul>
        <li>Dữ liệu gồm một số chương trình và tài liệu công khai được thu thập tại một thời điểm, không phải toàn bộ chương trình hiện có.</li>
        <li>Dữ liệu không tự động cập nhật. Hạn nộp, điều kiện, số tiền hay số suất có thể đã thay đổi sau thời điểm thu thập.</li>
        <li>Thông tin chưa có trong nguồn không có nghĩa là không tồn tại.</li>
      </ul>

      <h2>3. Câu trả lời của AI</h2>
      <ul>
        <li>Câu trả lời của Chat AI do mô hình ngôn ngữ (OpenAI, dự phòng là Google Gemini) viết dựa trên các đoạn trích nguồn. Câu trả lời có thể thiếu, lỗi thời, hiểu sai nguồn hoặc sai.</li>
        <li>Số nguồn trong câu trả lời chỉ cho biết đoạn trích có chứa dữ kiện tương ứng. Hãy mở nguồn để tự kiểm tra.</li>
        <li><strong>Trước khi nộp hồ sơ hay ra quyết định, bạn phải đối chiếu với thông báo chính thức</strong> của HUST hoặc đơn vị cấp học bổng. Bạn tự chịu trách nhiệm về quyết định của mình.</li>
      </ul>

      <h2>4. Tài khoản</h2>
      <ul>
        <li>Đăng nhập bằng tài khoản Google là không bắt buộc, chỉ dùng để lưu chương trình và lịch sử Chat AI.</li>
        <li>Bạn chịu trách nhiệm với hoạt động trên tài khoản của mình. Bạn có thể xóa tài khoản bất cứ lúc nào trong menu tài khoản.</li>
      </ul>

      <h2>5. Sử dụng dịch vụ</h2>
      <p>Bạn không được:</p>
      <ul>
        <li>tìm cách vượt giới hạn lượt hỏi, ví dụ dùng công cụ tự động hoặc nhiều tài khoản;</li>
        <li>thu thập dữ liệu hàng loạt;</li>
        <li>tấn công, dò quét hoặc làm gián đoạn hệ thống;</li>
        <li>dùng Chat AI để tạo nội dung vi phạm pháp luật hoặc chính sách sử dụng của OpenAI hoặc Google Gemini;</li>
        <li>nhập thông tin cá nhân nhạy cảm của bạn hoặc của người khác.</li>
      </ul>
      <p>Người vận hành có thể giới hạn hoặc tạm dừng truy cập để bảo vệ hệ thống.</p>

      <h2>6. Giới hạn lượt hỏi và gián đoạn dịch vụ</h2>
      <ul>
        <li>Chat AI có giới hạn số lượt hỏi theo phút, theo ngày và tổng ngân sách sử dụng mô hình mỗi ngày. Khách chưa đăng nhập có giới hạn thấp hơn và dùng chung hạn mức. Khi chạm giới hạn, bạn cần chờ sang khung thời gian tiếp theo.</li>
        <li>Câu hỏi đầu tiên sau một thời gian không có người dùng có thể mất khoảng một phút vì máy chủ khởi động lại.</li>
        <li>Dịch vụ chạy trên hạ tầng và gói mô hình miễn phí có hạn mức. Dịch vụ có thể chậm, gián đoạn, thay đổi giới hạn hoặc ngừng hoạt động mà không báo trước, đặc biệt sau khi đồ án kết thúc.</li>
      </ul>

      <h2>7. Quyền sở hữu nội dung và tài liệu nguồn</h2>
      <ul>
        <li>Tài liệu nguồn thuộc quyền của HUST, trường đối tác hoặc đơn vị phát hành. ScholarLens chỉ hiển thị đoạn trích ngắn và liên kết tới nguồn để tham khảo.</li>
        <li>Nếu bạn là chủ sở hữu tài liệu và muốn gỡ đoạn trích, hãy liên hệ theo mục 9.</li>
        <li>Câu hỏi và hội thoại là của bạn. ScholarLens chỉ dùng chúng để cung cấp dịch vụ, theo Chính sách quyền riêng tư.</li>
      </ul>

      <h2>8. Thay đổi điều khoản</h2>
      <p>Điều khoản có thể được cập nhật; ngày cập nhật ghi ở đầu trang. Tiếp tục sử dụng sau khi cập nhật nghĩa là bạn đồng ý với nội dung mới.</p>

      <h2>9. Liên hệ</h2>
      <ContactText />
    </LegalPage>
  );
}
