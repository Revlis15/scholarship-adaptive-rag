import type { Metadata } from "next";
import { ContactText, LegalPage } from "../r3/Legal";

export const metadata: Metadata = { title: "Chính sách quyền riêng tư – ScholarLens" };

export default function PrivacyPage() {
  return (
    <LegalPage title="Chính sách quyền riêng tư" current="privacy">
      <p>
        Trang này mô tả dữ liệu ScholarLens thu thập, mục đích sử dụng, nơi và thời gian lưu giữ, và cách bạn tự xóa dữ liệu.
        Nội dung mô tả hệ thống đang chạy, không phải cam kết vượt quá những gì hệ thống làm được.
      </p>

      <h2>1. ScholarLens là gì</h2>
      <p>
        ScholarLens là sản phẩm đồ án tốt nghiệp, giúp sinh viên Đại học Bách khoa Hà Nội (HUST) tra cứu học bổng và chương
        trình trao đổi quốc tế. Bạn có thể xem danh mục chương trình (Khám phá) và hỏi Chat AI. Đây không phải kênh chính
        thức của HUST hay của đơn vị cấp học bổng.
      </p>

      <h2>2. Khi bạn không đăng nhập</h2>
      <ul>
        <li>Hội thoại chỉ nằm trong trang đang mở và mất khi bạn tải lại hoặc đóng trang. ScholarLens không lưu nội dung câu hỏi hay câu trả lời của khách.</li>
        <li>Để chống lạm dụng, máy chủ đếm số lượt hỏi trong từng phút và từng ngày. Bộ đếm này không chứa nội dung câu hỏi, không chứa địa chỉ IP gốc và được dọn sau khoảng 2 ngày.</li>
        <li>ScholarLens không dùng cookie quảng cáo hay công cụ phân tích hành vi của bên thứ ba.</li>
      </ul>

      <h2>3. Khi bạn đăng nhập bằng Google</h2>
      <p>Đăng nhập là không bắt buộc. ScholarLens chỉ yêu cầu các quyền cơ bản <code>openid</code>, <code>email</code> và <code>profile</code>, và lưu:</p>
      <ul>
        <li>mã định danh tài khoản Google, địa chỉ email, tên hiển thị và đường dẫn ảnh đại diện;</li>
        <li>các chương trình bạn đã lưu;</li>
        <li>lịch sử Chat AI: câu hỏi, câu trả lời và tên các nguồn được dẫn.</li>
      </ul>
      <p>
        ScholarLens không yêu cầu quyền đọc Gmail, danh bạ hay Google Drive. Phiên đăng nhập được giữ trong một cookie đã mã
        hóa và hết hạn sau 8 giờ.
      </p>

      <h2>4. Dữ liệu gửi tới OpenAI và Google Gemini</h2>
      <p>
        Chat AI dùng OpenAI API để viết câu trả lời. Khi OpenAI không dùng được hoặc ngân sách đã hết, hệ thống chuyển sang
        Google Gemini API ở gói miễn phí (Free Tier). Với mỗi câu hỏi, máy chủ ScholarLens gửi tới nhà cung cấp mô hình:
      </p>
      <ul>
        <li>câu hỏi của bạn;</li>
        <li>một số lượt trao đổi gần nhất trong cùng cuộc trò chuyện;</li>
        <li>các đoạn trích từ nguồn đã lập chỉ mục.</li>
      </ul>
      <p>
        Nếu bạn chọn một chương trình, mã chương trình và kỳ tuyển được dùng trên máy chủ ScholarLens để chỉ tìm trong tài liệu
        của chương trình đó. Nhà cung cấp mô hình không nhận mã này.
      </p>
      <p>Tên, email và tài khoản của bạn không được gửi kèm.</p>
      <p>
        <strong>OpenAI:</strong> theo mặc định, OpenAI không dùng dữ liệu gửi qua API để huấn luyện mô hình, và có thể giữ nhật
        ký chống lạm dụng, gồm câu hỏi và câu trả lời, tối đa 30 ngày hoặc lâu hơn khi pháp luật yêu cầu hay để ngăn tác hại. ScholarLens yêu cầu OpenAI không lưu câu trả lời để truy
        xuất lại. Xem{" "}
        <a href="https://developers.openai.com/api/docs/guides/your-data" rel="noopener noreferrer" target="_blank">cách OpenAI xử lý dữ liệu API</a>.
      </p>
      <p>
        <strong>Google Gemini:</strong> theo điều khoản của Gemini API cho dịch vụ miễn phí, Google có thể dùng nội dung gửi tới API và câu trả lời để cung
        cấp, cải thiện và phát triển sản phẩm. Người đánh giá của Google có thể đọc nội dung này sau khi nó được tách khỏi tài
        khoản và khóa API. Vì vậy, <strong>đừng nhập thông tin cá nhân nhạy cảm hoặc bí mật vào Chat AI</strong>, chẳng hạn
        số giấy tờ tùy thân, điểm số kèm danh tính hay thông tin sức khỏe. Xem{" "}
        <a href="https://ai.google.dev/gemini-api/terms" rel="noopener noreferrer" target="_blank">Điều khoản bổ sung của Gemini API</a>.
      </p>

      <h2>5. Mục đích sử dụng</h2>
      <ul>
        <li>Cung cấp tính năng: trả lời câu hỏi, lưu chương trình, mở lại hội thoại.</li>
        <li>Giới hạn lượt hỏi và ngân sách sử dụng mô hình để dịch vụ không bị lạm dụng.</li>
        <li>Vận hành và khắc phục sự cố.</li>
      </ul>
      <p>ScholarLens không bán dữ liệu, không dùng dữ liệu cho quảng cáo và không chia sẻ cho bên khác ngoài các dịch vụ hạ tầng nêu ở mục 6 và các nhà cung cấp mô hình ở mục 4.</p>

      <h2>6. Nơi lưu trữ và thời hạn lưu giữ</h2>
      <p>Dữ liệu được lưu trên Google Cloud, khu vực Singapore (<code>asia-southeast1</code>).</p>
      <table className="legal-table">
        <thead>
          <tr><th scope="col">Dữ liệu</th><th scope="col">Thời hạn</th></tr>
        </thead>
        <tbody>
          <tr>
            <td>Tài khoản, chương trình đã lưu, lịch sử Chat AI</td>
            <td>Đến khi bạn xóa, hoặc đến khi đồ án ngừng vận hành. Mỗi tài khoản giữ tối đa 200 cuộc trò chuyện gần nhất; cuộc cũ hơn tự động bị xóa.</td>
          </tr>
          <tr>
            <td>Bộ đếm lượt hỏi</td>
            <td>Khoảng 2 ngày.</td>
          </tr>
          <tr>
            <td>Bản ghi quyết toán ngân sách mô hình: mã nội bộ của tài khoản (với khách là một mã chung), số token, thời điểm, kết quả</td>
            <td>Không tự động xóa và không bị xóa cùng tài khoản. Bản ghi này không chứa nội dung câu hỏi, email hay tên.</td>
          </tr>
          <tr>
            <td>Nhật ký truy cập do Google Cloud Run tự ghi: địa chỉ IP, trình duyệt, đường dẫn, thời điểm</td>
            <td>30 ngày. Nhật ký của ứng dụng không ghi nội dung câu hỏi, câu trả lời hay email.</td>
          </tr>
          <tr>
            <td>Bản sao lưu cơ sở dữ liệu</td>
            <td>Bản tự động hằng ngày, giữ 7 bản gần nhất. Bản sao lưu thủ công trước các lần thay đổi lớn được giữ đến khi người vận hành xóa. Chỉ dùng để khôi phục khi có sự cố.</td>
          </tr>
        </tbody>
      </table>

      <h2>7. Quyền của bạn: xem, xóa và rút quyền</h2>
      <ul>
        <li><strong>Xóa một cuộc trò chuyện:</strong> trong danh sách Gần đây ở thanh bên (trên điện thoại: nút menu), bấm nút xóa cạnh cuộc trò chuyện.</li>
        <li><strong>Xóa toàn bộ lịch sử Chat AI:</strong> dưới danh sách Gần đây, chọn “Xóa toàn bộ lịch sử…”.</li>
        <li><strong>Xóa tài khoản:</strong> trong menu tài khoản, chọn “Xóa tài khoản và dữ liệu…”. Thao tác này xóa ngay thông tin tài khoản, chương trình đã lưu và toàn bộ lịch sử, không thể hoàn tác.</li>
        <li><strong>Rút quyền truy cập Google:</strong> tại <a href="https://myaccount.google.com/permissions" rel="noopener noreferrer" target="_blank">myaccount.google.com/permissions</a>. Rút quyền không tự xóa dữ liệu đã lưu, vì vậy hãy xóa tài khoản trước.</li>
      </ul>
      <p>
        Dữ liệu đã xóa có thể còn trong các bản sao lưu nêu ở mục 6 đến khi bản sao lưu đó hết hạn hoặc bị xóa. Nội dung đã
        gửi tới OpenAI hoặc Google Gemini nằm ngoài khả năng xóa của ScholarLens.
      </p>

      <h2>8. Bảo mật và giới hạn</h2>
      <ul>
        <li>Kết nối dùng HTTPS. Máy chủ tìm kiếm và trả lời không mở cho Internet; chỉ máy chủ web của ScholarLens gọi được.</li>
        <li>Mỗi truy vấn dữ liệu tài khoản được giới hạn theo tài khoản đang đăng nhập. Mật khẩu kết nối và khóa API được lưu trong Google Secret Manager, không nằm trong mã nguồn.</li>
        <li>Người phát triển đồ án có quyền quản trị hạ tầng và cơ sở dữ liệu để vận hành và khắc phục sự cố.</li>
        <li>ScholarLens là sản phẩm của sinh viên, chưa qua kiểm toán bảo mật độc lập và không cam kết tuyệt đối không có sự cố. Không nhập thông tin bạn không muốn bị lộ.</li>
      </ul>

      <h2>9. Thay đổi chính sách</h2>
      <p>Khi cách hệ thống xử lý dữ liệu thay đổi, trang này được cập nhật cùng ngày cập nhật ở đầu trang.</p>

      <h2>10. Liên hệ</h2>
      <ContactText />
    </LegalPage>
  );
}
