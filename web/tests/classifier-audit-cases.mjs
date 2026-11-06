// Classifier audit matrix (v1.1 F-08 pass). Each expected topic was written by hand from what the
// question asks, before running classifyQ; it is never derived from the classifier. `clash` lists the
// keywords of another topic that the question also contains. `src` names the review that found it.
export const AUDIT_CASES = [
  // Eligibility
  { q: "Tôi có đáp ứng điều kiện của chương trình này không?", want: "eligibility", why: "asks whether the learner meets the conditions", clash: [], src: "F-02 prompt" },
  { q: "Tôi có đáp ứng điều kiện học bổng này không?", want: "eligibility", why: "conditions; 'học bổng' only names the opportunity", clash: ["học bổng"], src: "F-02" },
  { q: "Chương trình có hạn chế đối tượng tham gia không?", want: "eligibility", why: "a restriction on who may join", clash: ["hạn"], src: "F-08" },
  { q: "Điều kiện tham gia có hạn chế đối với sinh viên năm nhất không?", want: "eligibility", why: "a restriction on first-year students", clash: ["hạn"], src: "F-08" },
  { q: "Có giới hạn độ tuổi ứng tuyển không?", want: "eligibility", why: "an age limit", clash: ["hạn"], src: "F-08 task" },
  { q: "Sinh viên năm nhất có bị hạn chế tham gia không?", want: "eligibility", why: "a restriction on a student group", clash: ["hạn"], src: "F-08 task" },
  { q: "Điều kiện nhận học bổng là gì?", want: "eligibility", why: "conditions to receive it", clash: ["học bổng"], src: "F-08 task" },
  { q: "Chương trình giới hạn đối tượng là sinh viên ngành nào?", want: "eligibility", why: "which majors may apply", clash: ["hạn"], src: "F-08 task" },
  { q: "Có yêu cầu chứng chỉ tiếng Anh không?", want: "eligibility", why: "a language requirement", clash: [], src: "audit" },
  { q: "Điều kiện nhận học bổng hỗ trợ kinh phí là gì?", want: "eligibility", why: "conditions; funding words name the scholarship", clash: ["học bổng", "kinh phí", "phí"], src: "F-07" },
  { q: "Ai được tham gia chương trình trao đổi này?", want: "eligibility", why: "who may join", clash: [], src: "audit" },
  // Deadlines
  { q: "Hạn nộp hồ sơ là khi nào?", want: "deadlines", why: "asks when", clash: ["nộp", "hồ sơ"], src: "F-08 control" },
  { q: "Hạn cuối đăng ký chương trình là ngày nào?", want: "deadlines", why: "asks the last day", clash: [], src: "F-08 task" },
  { q: "Mốc thời gian tuyển sinh gồm những gì?", want: "deadlines", why: "asks the timeline", clash: [], src: "F-08 task" },
  { q: "Có thể gia hạn thời gian nộp hồ sơ không?", want: "deadlines", why: "an extension of the due date", clash: ["nộp", "hồ sơ"], src: "F-08 task" },
  { q: "Deadline ứng tuyển đã kết thúc chưa?", want: "deadlines", why: "whether the due date passed", clash: [], src: "F-08 task" },
  { q: "HẠN NỘP học bổng?", want: "deadlines", why: "the due date, in capitals", clash: ["học bổng", "nộp"], src: "audit" },
  { q: "Thời hạn nộp hồ sơ học bổng", want: "deadlines", why: "the time limit to submit", clash: ["hồ sơ", "học bổng", "nộp"], src: "audit" },
  { q: "Hạn nộp học phí là khi nào?", want: "deadlines", why: "asks when; the fee is the object", clash: ["học phí", "nộp"], src: "audit" },
  // Benefits
  { q: "Chương trình trao đổi Ulsan hỗ trợ kinh phí như thế nào?", want: "benefits", why: "funding given", clash: ["phí"], src: "F-07" },
  { q: "Có học bổng hoặc hỗ trợ sinh hoạt phí không?", want: "benefits", why: "living allowance", clash: ["phí"], src: "F-07" },
  { q: "Được nhận trợ cấp sinh hoạt không?", want: "benefits", why: "an allowance", clash: [], src: "F-07" },
  { q: "Học bổng có hỗ trợ học phí không?", want: "benefits", why: "tuition is covered", clash: ["học phí"], src: "F-07" },
  { q: "Quyền lợi của sinh viên trao đổi là gì?", want: "benefits", why: "benefits", clash: [], src: "audit" },
  { q: "Mức học bổng là bao nhiêu?", want: "benefits", why: "the amount", clash: [], src: "audit" },
  // Obligations
  { q: "Phí ký túc xá bao nhiêu?", want: "obligations", why: "a fee to pay", clash: [], src: "F-07" },
  { q: "Có bắt buộc mua bảo hiểm không?", want: "obligations", why: "compulsory insurance", clash: [], src: "F-07" },
  { q: "Học bổng này có những khoản phí hoặc bảo hiểm nào phải đóng?", want: "obligations", why: "fees the student pays", clash: ["học bổng"], src: "F-07" },
  { q: "Sinh viên phải tự chi trả những khoản kinh phí nào?", want: "obligations", why: "costs the student pays", clash: ["kinh phí"], src: "F-07" },
  { q: "Có phải nộp học phí không?", want: "obligations", why: "tuition to pay", clash: ["nộp"], src: "F-07" },
  { q: "Nghĩa vụ sau khi nhận học bổng là gì?", want: "obligations", why: "duties after the award", clash: ["học bổng"], src: "audit" },
  // Documents
  { q: "Hồ sơ cần những giấy tờ gì?", want: "documents", why: "which papers", clash: [], src: "F-07 control" },
  { q: "Hồ sơ ứng tuyển gồm những gì?", want: "documents", why: "the application file", clash: [], src: "audit" },
  { q: "Cần chuẩn bị giấy tờ gì để đăng ký?", want: "documents", why: "which papers", clash: [], src: "audit" },
  // Process
  { q: "Có phải nộp hồ sơ bản cứng không?", want: "process", why: "how to submit (paper)", clash: ["hồ sơ", "phải nộp"], src: "audit (F-07 side effect)" },
  { q: "Quy trình nộp hồ sơ như thế nào?", want: "process", why: "the submission steps", clash: ["hồ sơ"], src: "audit" },
  { q: "Nộp hồ sơ ở đâu?", want: "process", why: "where to submit", clash: ["hồ sơ"], src: "audit" },
  { q: "Nộp hồ sơ theo hình thức nào?", want: "process", why: "R3 sample text typed by hand", clash: ["hồ sơ"], src: "audit" },
  // Credit
  { q: "Tín chỉ có được công nhận không?", want: "credit", why: "credit transfer", clash: [], src: "audit" },
  // No topic
  { q: "Xin chào", want: null, why: "no topic: no HUST pointer", clash: [], src: "audit" },
];

// Questions that ask two things. They are reported with the actual topic, not asserted: choosing one
// is a rule, not a fact about the question.
export const AMBIGUOUS_CASES = [
  "Điều kiện và hạn nộp hồ sơ là gì?",
  "Học bổng được chi trả khi nào?",
  "Bằng cấp có được công nhận không?",
];
